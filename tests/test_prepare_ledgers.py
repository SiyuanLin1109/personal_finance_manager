"""T24 只在临时目录验证样本内容、独立复位和复位失败保护。"""

import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app import create_app
from tests.prepare_ledgers import copy_application, prepare_sample
from tests.start_sample import START_MONTHS, sample_path


class SampleTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve() / "instance" / "t24"

    def prepare(self, name):
        self.assertTrue(prepare_sample(self.folder, name))
        return sample_path(self.folder, name)

    def report(self, path, month):
        app = create_app({"TESTING": True, "DATABASE": path})
        response = app.test_client().post("/api/month-view", json={"month": month})
        self.assertEqual(response.status_code, 200)
        return response.json["data"]

    def test_application_copy_excludes_original_instance(self):
        copy_application(self.folder)
        self.assertFalse((self.folder / "instance").exists())
        for file in (
            "app.py", "start_sample.py", "schema.sql", "templates/index.html",
            "static/js/month.js", "static/vendor/echarts/echarts.min.js",
        ):
            self.assertTrue((self.folder / file).is_file())
        path = self.prepare("leap")
        before = path.read_bytes()
        copy_application(self.folder)
        self.assertEqual(path.read_bytes(), before)

    def test_blank_ledgers_are_separate_and_have_only_presets(self):
        paths = [self.prepare(name) for name in ("empty", "rehearsal", "recording")]
        for path in paths:
            with closing(sqlite3.connect(path)) as db:
                for table in ("entries", "monthly_budgets", "category_budgets"):
                    self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM categories").fetchone()[0], 11)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM channels").fetchone()[0], 3)
                self.assertEqual(db.execute("SELECT limit_cents FROM settings").fetchone()[0], 2000)
                with db:
                    db.execute("INSERT INTO channels(name) VALUES ('校园卡')")

    def test_income_and_leap_month(self):
        income = self.report(self.prepare("income"), "2024-02")
        self.assertEqual(income["summary"]["balance_cents"], 400000)
        self.assertFalse(income["has_expense"])
        path = self.prepare("leap")
        feb = self.report(path, "2024-02")
        daily = [0] * 29
        daily[4] = daily[7] = 2000
        self.assertEqual(feb["daily_expense_cents"], daily)
        self.assertEqual(feb["small"], {"count": 2, "amount_cents": 2000, "limit_cents": 2000})
        self.assertEqual(self.report(path, "2024-03")["summary"]["expense_cents"], 100)

    def test_year_starts_before_budget_rollover(self):
        path = self.prepare("year")
        dec = self.report(path, START_MONTHS["year"])
        self.assertEqual(dec["budget"]["total"]["spent_cents"], 10000)
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("SELECT month FROM monthly_budgets").fetchall(), [("2024-12",)])
        jan = self.report(path, "2025-01")["budget"]
        self.assertEqual(jan["total"]["amount_cents"], 300000)
        self.assertEqual(jan["categories"][0]["amount_cents"], 120000)
        self.assertEqual(jan["total"]["spent_cents"], 0)

    def test_transfer_and_two_fault_baselines(self):
        path = self.prepare("transfer")
        march = self.report(path, "2024-03")["budget"]
        april = self.report(path, "2024-04")["budget"]
        self.assertEqual(march["categories"][0]["spent_cents"], 8000)
        self.assertEqual(april["categories"][0]["category_name"], "交通")
        self.assertEqual(april["total"]["spent_cents"], 0)
        path = self.prepare("fault-entry")
        entry, = self.report(path, "2024-03")["entries"]
        self.assertEqual((entry["occurred_on"], entry["amount_cents"]), ("2024-03-31", 1250))
        self.assertEqual(self.report(path, "2024-04")["entries"], [])
        report = self.report(self.prepare("fault-budget"), "2024-03")
        self.assertEqual(report["entries"], [])
        self.assertEqual(report["budget"]["total"]["amount_cents"], 100000)
        items = report["budget"]["categories"]
        self.assertEqual({c["category_name"]: c["amount_cents"] for c in items},
                         {"餐饮": 80000, "交通": 20000})

    def test_dense_month(self):
        report = self.report(self.prepare("performance"), "2024-02")
        entries = report["entries"]
        self.assertEqual(len(entries), 10000)
        self.assertEqual(sum(e["direction"] == "income" for e in entries), 2000)
        self.assertTrue(all(report["daily_expense_cents"]))
        self.assertEqual(len(report["by_category"]), 6)
        self.assertEqual(report["budget"]["total"]["spent_cents"], 21598000)
        self.assertEqual(report["small"]["count"], 4000)

    def test_prepare_retains_changes_and_reset_only_rebuilds_one_sample(self):
        paths = {name: self.prepare(name) for name in START_MONTHS}
        for name, path in paths.items():
            with self.subTest(name=name):
                original = path.read_bytes()
                with closing(sqlite3.connect(path)) as db, db:
                    db.execute("UPDATE settings SET limit_cents = 2100")
                changed = path.read_bytes()
                self.assertNotEqual(changed, original)
                self.assertFalse(prepare_sample(self.folder, name))
                self.assertEqual(path.read_bytes(), changed)
                before = {p: p.read_bytes() for p in paths.values() if p != path}
                prepare_sample(self.folder, name, reset=True)
                self.assertEqual(path.read_bytes(), original)
                self.assertTrue(all(p.read_bytes() == data for p, data in before.items()))

    def test_invalid_name_or_failed_reset_keeps_existing_file(self):
        path = self.prepare("leap")
        before = path.read_bytes()
        with self.assertRaises(ValueError):
            prepare_sample(self.folder, "../../ledger", reset=True)
        with patch("tests.prepare_ledgers.seed", side_effect=sqlite3.DatabaseError):
            with self.assertRaises(sqlite3.DatabaseError):
                prepare_sample(self.folder, "leap", reset=True)
        self.assertEqual(path.read_bytes(), before)

    def test_reset_refuses_sqlite_sidecar(self):
        path = self.prepare("income")
        before = path.read_bytes()
        journal = path.with_name(path.name + "-journal")
        journal.touch()
        with self.assertRaises(RuntimeError):
            prepare_sample(self.folder, "income", reset=True)
        self.assertTrue(journal.exists())
        self.assertEqual(path.read_bytes(), before)
