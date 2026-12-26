"""T08 收支保存及月度明细测试。每项使用独立临时账本。"""

import unittest
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from app import create_app
from db import get_db


ENTRIES = "/api/entries"
MONTH_VIEW = "/api/month-view"


class EntryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config = {"TESTING": True, "DATABASE": Path(temp.name) / "ledger.sqlite3"}
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        options = self.client.get("/api/bootstrap").json["data"]
        self.categories = {
            (direction, item["name"]): item["id"]
            for direction, items in options["categories"].items()
            for item in items
        }
        self.channels = {item["name"]: item["id"] for item in options["channels"]}

    def form(self, day, amount, direction="expense", category="餐饮", channel="微信支付"):
        return {
            "direction": direction,
            "occurred_on": day,
            "amount_yuan": amount,
            "category_id": self.categories[direction, category],
            "channel_id": self.channels[channel],
        }

    def save(self, form):
        response = self.client.post(ENTRIES, json=form)
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json["ok"])
        data = response.json["data"]
        self.assertGreater(data["id"], 0)
        self.assertEqual(data["affected_months"], [form["occurred_on"][:7]])
        return data["id"]

    def entries(self, month):
        response = self.client.post(MONTH_VIEW, json={"month": month})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["ok"])
        self.assertEqual(response.json["data"]["month"], month)
        return response.json["data"]["entries"]

    def test_backdated_meal_and_salary_survive_restart(self):
        salary = self.save(self.form("2024-04-01", "4000.00", "income", "工资", "银行卡"))
        april = self.entries("2024-04")
        meal = self.save(self.form("2024-03-31", "12.50"))
        self.assertEqual(self.entries("2024-04"), april)
        self.client = create_app(self.config).test_client()
        for month, entry_id, day, direction, cents, category, channel in (
            ("2024-03", meal, "2024-03-31", "expense", 1250, "餐饮", "微信支付"),
            ("2024-04", salary, "2024-04-01", "income", 400000, "工资", "银行卡"),
        ):
            expected = {
                "id": entry_id, "direction": direction, "occurred_on": day,
                "amount_cents": cents, "category_id": self.categories[direction, category],
                "category_name": category, "channel_id": self.channels[channel],
                "channel_name": channel,
            }
            self.assertEqual(self.entries(month), [expected])

    def test_mixed_entries_ordered_by_date_then_id(self):
        travel = self.save(self.form("2024-02-08", "8", category="交通", channel="支付宝"))
        salary = self.save(self.form("2024-02-05", "1000", "income", "工资", "银行卡"))
        previous = self.save(self.form("2024-01-01", "600", "income", "工资", "银行卡"))
        self.client = create_app(self.config).test_client()
        self.assertEqual([row["id"] for row in self.entries("2024-01")], [previous])
        self.assertEqual([row["id"] for row in self.entries("2024-02")], [travel, salary])
        meal = self.save(self.form("2024-02-08", "12"))
        self.assertEqual([row["id"] for row in self.entries("2024-02")], [meal, travel, salary])

    def test_month_boundaries_and_empty_months(self):
        for day in ("2023-12-31", "2024-01-01", "2024-02-01", "2024-02-29", "2024-03-01"):
            self.save(self.form(day, "0.01"))
        for month, days in (
            ("2023-12", ["2023-12-31"]),
            ("2024-01", ["2024-01-01"]),
            ("2024-02", ["2024-02-29", "2024-02-01"]),
            ("2024-03", ["2024-03-01"]),
            ("0001-01", []),
            ("9999-12", []),
        ):
            with self.subTest(month=month):
                self.assertEqual([row["occurred_on"] for row in self.entries(month)], days)

    def test_shared_channel_and_same_name_categories(self):
        today = date.today().isoformat()
        self.save(self.form(today, "0.01", "expense", "其他"))
        self.save(self.form(today, "8.5", "income", "其他"))
        income, expense = self.entries(today[:7])
        self.assertEqual(income["category_id"], self.categories["income", "其他"])
        self.assertEqual(expense["category_id"], self.categories["expense", "其他"])
        self.assertEqual(income["channel_id"], expense["channel_id"])
        self.assertEqual([income["amount_cents"], expense["amount_cents"]], [850, 1])

    def test_invalid_entries_do_not_change_ledger(self):
        form = self.form("2024-02-29", "12")
        self.save(form)
        before = self.entries("2024-02")
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        for field, value in (
            ("direction", "invalid"), ("amount_yuan", "1.234"), ("amount_yuan", 12),
            ("occurred_on", "2024-02-30"), ("occurred_on", tomorrow),
            ("category_id", self.categories["income", "工资"]), ("channel_id", 99999),
        ):
            with self.subTest(field=field, value=value):
                response = self.client.post(ENTRIES, json={**form, field: value})
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json["error"]["code"], "INVALID_FIELD")
                self.assertEqual(response.json["error"]["field"], field)
        self.assertEqual(self.entries("2024-02"), before)
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM entries").fetchone()[0], 1)

    def test_invalid_month_and_json(self):
        for payload in ({}, {"month": "2024-13"}, {"month": "2024-2"}):
            response = self.client.post(MONTH_VIEW, json=payload)
            self.assertEqual(response.status_code, 422)
            self.assertEqual(response.json["error"]["field"], "month")
        for path in (ENTRIES, MONTH_VIEW):
            response = self.client.post(path, data="{", content_type="application/json")
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json["error"]["code"], "INVALID_JSON")
            self.assertEqual(self.client.post(path, json=[]).status_code, 422)

    def test_failed_insert_rolls_back_without_exposing_details(self):
        form = self.form("2024-02-01", "8.50")
        self.save(form)
        before = self.entries("2024-02")
        with self.app.app_context():
            get_db().execute("""
                CREATE TRIGGER fail_entry AFTER INSERT ON entries
                BEGIN
                    SELECT RAISE(FAIL, 'private storage details');
                END
            """)
        response = self.client.post(ENTRIES, json=form)
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json["error"]["code"], "STORAGE_ERROR")
        self.assertNotIn("private storage details", response.get_data(as_text=True))
        self.assertEqual(self.entries("2024-02"), before)
