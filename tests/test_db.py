"""T03 账本初始化测试，所有写入都使用临时数据库。"""

import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from app import create_app
from db import get_db


class LedgerInitTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "ledger.sqlite3"

    def start_app(self):
        return create_app({"TESTING": True, "DATABASE": self.path})

    def test_schema_and_presets(self):
        with self.start_app().app_context():
            db = get_db()
            tables = db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
            self.assertEqual(
                {row["name"] for row in tables},
                {"categories", "channels", "entries", "monthly_budgets", "category_budgets", "settings",
                 "account_details", "entry_titles", "transfers", "goals", "deposits",
                 "bills", "bill_payments", "preferences"},
            )
            index = db.execute("PRAGMA index_xinfo(idx_entries_date_id)")
            self.assertEqual(
                [(row["name"], row["desc"]) for row in index if row["key"]],
                [("occurred_on", 1), ("id", 1)],
            )
            for direction, expected in (
                ("expense", ["服饰", "餐饮", "居住", "交通", "平台订阅", "其他"]),
                ("income", ["工资", "生活费", "兼职", "奖金", "其他"]),
            ):
                rows = db.execute("SELECT name FROM categories WHERE direction = ?", (direction,))
                self.assertCountEqual([row["name"] for row in rows], expected)
            self.assertCountEqual(
                [row["name"] for row in db.execute("SELECT name FROM channels")],
                ["微信支付", "支付宝", "银行卡"],
            )
            self.assertEqual(db.execute("SELECT limit_cents FROM settings WHERE id=1").fetchone()[0], 2000)

    def test_restart_preserves_data(self):
        with self.start_app().app_context():
            with get_db() as db:
                db.execute("UPDATE settings SET limit_cents=1000 WHERE id=1")
                db.execute("INSERT INTO categories(direction, name) VALUES ('expense', '学习')")
                db.execute("INSERT INTO channels(name) VALUES ('校园卡')")
                db.execute("""
                    INSERT INTO entries(direction, occurred_on, amount_cents, category_id, channel_id)
                    SELECT c.direction, '2024-02-29', 600, c.id, h.id
                    FROM categories c CROSS JOIN channels h
                    WHERE c.direction='expense' AND c.name='学习' AND h.name='校园卡'
                """)
            before = list(db.iterdump())

        with self.start_app().app_context():
            db = get_db()
            self.assertEqual(db.execute("SELECT limit_cents FROM settings WHERE id=1").fetchone()[0], 1000)
            self.assertEqual(db.execute("SELECT amount_cents FROM entries").fetchone()[0], 600)
            self.assertEqual(list(db.iterdump()), before)

    def test_constraints(self):
        with self.start_app().app_context():
            db = get_db()
            self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            for sql in (
                "INSERT INTO categories(direction, name) VALUES ('expense', '其他')",
                "INSERT INTO channels(name) VALUES ('银行卡')",
                "UPDATE settings SET limit_cents=0",
                "UPDATE settings SET limit_cents=1.5",
                "INSERT INTO settings(id, limit_cents) VALUES (2, 1000)",
                """INSERT INTO entries(direction, occurred_on, amount_cents, category_id, channel_id)
                   SELECT 'expense', '2024-02-29', 600, c.id, h.id
                   FROM categories c CROSS JOIN channels h
                   WHERE c.direction='income' AND c.name='其他' AND h.name='银行卡'""",
            ):
                with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError), db:
                    db.execute(sql)

    def test_failure_rolls_back_schema_and_presets(self):
        # 在写入类别之后让渠道初始化失败，确认新表和预设一起回滚。
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                CREATE TABLE channels (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
                CREATE TRIGGER fail_seed BEFORE INSERT ON channels
                BEGIN
                    SELECT RAISE(ABORT, 'test failure');
                END;
            """)
            before = list(db.iterdump())
        with self.assertRaisesRegex(sqlite3.IntegrityError, "test failure"):
            self.start_app()
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(list(db.iterdump()), before)
