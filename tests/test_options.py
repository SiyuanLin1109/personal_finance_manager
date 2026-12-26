"""T07 选项接口测试。每项用例只读写自己的临时账本。"""

import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from app import create_app
from db import get_db
from validation import validate_entry


CATEGORIES = "/api/categories"
CHANNELS = "/api/channels"


class OptionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config = {"TESTING": True, "DATABASE": Path(temp.name) / "ledger.sqlite3"}
        self.app = create_app(self.config)
        self.client = self.app.test_client()

    def bootstrap(self):
        response = self.client.get("/api/bootstrap")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["ok"])
        return response.json["data"]

    def create_option(self, path, **fields):
        response = self.client.post(path, json=fields)
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json["ok"])
        option = response.json["data"]
        self.assertGreater(option["id"], 0)
        self.assertEqual(option, {**fields, "name": fields["name"].strip(), "id": option["id"]})
        return option["id"]

    def assert_error(self, response, status, code, field):
        self.assertEqual(response.status_code, status)
        self.assertFalse(response.json["ok"])
        error = response.json["error"]
        self.assertEqual(error["code"], code)
        self.assertEqual(error["field"], field)
        self.assertTrue(error["message"])

    def test_bootstrap_presets_and_current_settings(self):
        data = self.bootstrap()
        self.assertEqual(data["today"], date.today().isoformat())
        self.assertEqual(data["limit_cents"], 2000)
        self.assertEqual(set(data["categories"]), {"income", "expense"})
        groups = data["categories"]
        for items, names in (
            (groups["expense"], ["服饰", "餐饮", "居住", "交通", "平台订阅", "其他"]),
            (groups["income"], ["工资", "生活费", "兼职", "奖金", "其他"]),
            (data["channels"], ["微信支付", "支付宝", "银行卡"]),
        ):
            self.assertEqual([item["name"] for item in items], names)
            for item in items:
                self.assertEqual(set(item), {"id", "name"})
                self.assertGreater(item["id"], 0)
        self.assertNotEqual(groups["expense"][-1]["id"], groups["income"][-1]["id"])
        with self.app.app_context():
            with get_db() as db:
                db.execute("UPDATE settings SET limit_cents=1000 WHERE id=1")
        self.assertEqual(self.bootstrap()["limit_cents"], 1000)

    def test_add_read_and_restart(self):
        learning = self.create_option(CATEGORIES, direction="expense", name=" 学习　")
        fee = self.create_option(CATEGORIES, direction="income", name="稿费")
        card = self.create_option(CHANNELS, name="\t校园卡 ")
        cash = self.create_option(CHANNELS, name="现金")
        data = self.bootstrap()
        self.assertEqual(data["categories"]["expense"][-1], {"id": learning, "name": "学习"})
        self.assertEqual(data["categories"]["income"][-1], {"id": fee, "name": "稿费"})
        self.assertEqual(data["channels"][-2:], [
            {"id": card, "name": "校园卡"}, {"id": cash, "name": "现金"},
        ])
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.assertEqual(self.bootstrap(), data)
        with self.app.app_context():
            db = get_db()
            for direction, category, channel in (
                ("expense", learning, card), ("income", fee, cash), ("expense", learning, cash),
            ):
                validate_entry(db, {
                    "direction": direction, "category_id": category, "channel_id": channel,
                    "occurred_on": data["today"], "amount_yuan": "6.00",
                })
            self.assertEqual(db.execute("SELECT count(*) FROM entries").fetchone()[0], 0)

    def test_same_name_across_directions_and_channels(self):
        name = "项目 A's"
        expense = self.create_option(CATEGORIES, direction="expense", name=name)
        income = self.create_option(CATEGORIES, direction="income", name=name)
        channel = self.create_option(CHANNELS, name=name)
        self.assertNotEqual(expense, income)
        data = self.bootstrap()
        self.assertIn({"id": expense, "name": name}, data["categories"]["expense"])
        self.assertIn({"id": income, "name": name}, data["categories"]["income"])
        self.assertIn({"id": channel, "name": name}, data["channels"])

    def test_reject_preset_and_custom_duplicates(self):
        for path, fields, preset, custom in (
            (CATEGORIES, {"direction": "expense"}, "其他", "学习"),
            (CATEGORIES, {"direction": "income"}, "其他", "稿费"),
            (CHANNELS, {}, "微信支付", "校园卡"),
        ):
            self.create_option(path, **fields, name=custom)
            before = self.bootstrap()
            for name in (preset, custom, f" {preset} ", f"\t{custom}　"):
                with self.subTest(fields=fields, name=name):
                    response = self.client.post(path, json={**fields, "name": name})
                    self.assert_error(response, 409, "DUPLICATE_NAME", "name")
            self.assertEqual(self.bootstrap(), before)

    def test_reject_missing_blank_or_invalid_names(self):
        before = self.bootstrap()
        for path, fields in (
            (CATEGORIES, {"direction": "income"}),
            (CATEGORIES, {"direction": "expense"}),
            (CHANNELS, {}),
        ):
            self.assert_error(self.client.post(path, json=fields), 422, "INVALID_FIELD", "name")
            for name in ("", " \t\n　", None, 1, True, [], {}, "a\x00b", "\ud800"):
                with self.subTest(path=path, fields=fields, name=name):
                    response = self.client.post(path, json={**fields, "name": name})
                    self.assert_error(response, 422, "INVALID_FIELD", "name")
        self.assertEqual(self.bootstrap(), before)

    def test_invalid_direction(self):
        before = self.bootstrap()
        for fields in ({}, {"direction": "transfer"}, {"direction": None}, {"direction": []}):
            response = self.client.post(CATEGORIES, json={**fields, "name": "学习"})
            self.assert_error(response, 422, "INVALID_FIELD", "direction")
        self.assertEqual(self.bootstrap(), before)

    def test_invalid_request_body(self):
        for path in (CATEGORIES, CHANNELS):
            malformed = self.client.post(path, data="{", content_type="application/json")
            self.assert_error(malformed, 400, "INVALID_JSON", None)
            self.assert_error(self.client.post(path, data="{}"), 400, "INVALID_JSON", None)
            self.assert_error(self.client.post(path, json=[]), 422, "INVALID_FIELD", None)

    def test_storage_failure_rolls_back_without_exposing_details(self):
        before = self.bootstrap()
        with self.app.app_context():
            get_db().executescript("""
                CREATE TRIGGER fail_option AFTER INSERT ON channels
                BEGIN
                    SELECT RAISE(FAIL, 'private storage detail');
                END;
            """)
        response = self.client.post(CHANNELS, json={"name": "校园卡"})
        self.assert_error(response, 500, "STORAGE_ERROR", None)
        self.assertNotIn("private storage detail", response.text)
        self.assertEqual(self.bootstrap(), before)
