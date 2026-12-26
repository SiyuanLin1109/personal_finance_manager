"""T08、T11 收支保存、更正、删除及月度明细测试。每项使用独立临时账本。"""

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

    def assert_changed(self, response, entry_id, months):
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {
            "ok": True, "data": {"id": entry_id, "affected_months": months},
        })

    def test_same_month_correction_keeps_id_and_reports_month_once(self):
        form = self.form("2024-03-31", "12.50")
        entry_id = self.save(form)
        form["amount_yuan"] = "25.00"
        for _ in range(2):
            response = self.client.put(f"{ENTRIES}/{entry_id}", json=form)
            self.assert_changed(response, entry_id, ["2024-03"])
        row, = self.entries("2024-03")
        self.assertEqual((row["id"], row["amount_cents"]), (entry_id, 2500))

    def test_move_expense_and_change_all_four_fields(self):
        entry_id = self.save(self.form("2024-03-31", "80"))
        updated = self.form("2024-04-01", "60", category="交通", channel="支付宝")
        response = self.client.put(f"{ENTRIES}/{entry_id}", json=updated)
        self.assert_changed(response, entry_id, ["2024-03", "2024-04"])
        self.assertEqual(self.entries("2024-03"), [])
        row, = self.entries("2024-04")
        self.assertEqual(row, {
            "id": entry_id, "direction": "expense", "occurred_on": "2024-04-01",
            "amount_cents": 6000, "category_id": updated["category_id"],
            "category_name": "交通", "channel_id": updated["channel_id"], "channel_name": "支付宝",
        })
        self.assert_changed(self.client.delete(f"{ENTRIES}/{entry_id}"), entry_id, ["2024-04"])
        self.assertEqual(self.entries("2024-04"), [])

    def test_income_moves_back_across_year_then_is_deleted(self):
        entry_id = self.save(self.form("2024-01-01", "600", "income", "兼职", "银行卡"))
        path = f"{ENTRIES}/{entry_id}"
        updated = self.form("2023-12-31", "800", "income", "奖金", "微信支付")
        self.assert_changed(self.client.put(path, json=updated), entry_id, ["2024-01", "2023-12"])
        self.assertEqual(self.entries("2024-01"), [])
        row, = self.entries("2023-12")
        self.assertEqual((row["id"], row["direction"], row["amount_cents"]), (entry_id, "income", 80000))
        self.assertEqual((row["category_name"], row["channel_name"]), ("奖金", "微信支付"))
        self.assert_changed(self.client.delete(path), entry_id, ["2023-12"])
        self.client = create_app(self.config).test_client()
        self.assertEqual(self.entries("2023-12"), [])
        self.assertEqual(self.entries("2024-01"), [])

    def test_delete_only_target_and_reject_stale_requests(self):
        travel = self.save(self.form("2024-03-08", "8", category="交通"))
        meal = self.form("2024-03-08", "12")
        meal_id = self.save(meal)
        path = f"{ENTRIES}/{travel}"
        self.assert_changed(self.client.delete(path), travel, ["2024-03"])
        for response in (self.client.delete(path), self.client.put(path, json=meal)):
            self.assertEqual(response.status_code, 404)
            self.assertFalse(response.json["ok"])
            self.assertEqual(response.json["error"]["code"], "ENTRY_NOT_FOUND")
            self.assertEqual(response.json["error"]["field"], "id")
        row, = self.entries("2024-03")
        self.assertEqual((row["id"], row["amount_cents"]), (meal_id, 1200))

    def test_invalid_path_ids_cannot_change_entries(self):
        form = self.form("2024-03-31", "12.50")
        self.save(form)
        before = self.entries("2024-03")
        for value in ("0", "-1", "abc", "1.0", "１", str(2**63), "9" * 100):
            path = f"{ENTRIES}/{value}"
            for response in (self.client.put(path, json=form), self.client.delete(path)):
                with self.subTest(value=value, method=response.request.method):
                    self.assertEqual(response.status_code, 422)
                    self.assertEqual(response.json["error"]["field"], "id")
        self.assertEqual(self.entries("2024-03"), before)

    def test_invalid_edits_preserve_original_fields(self):
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        for direction, other in (("expense", "income"), ("income", "expense")):
            original = self.form("2024-03-31", "12.50", direction, "其他")
            entry_id = self.save(original)
            path = f"{ENTRIES}/{entry_id}"
            before = self.entries("2024-03")
            form = self.form("2024-04-01", "15", direction, "其他")
            cases = [(key, {k: v for k, v in form.items() if k != key}) for key in form]
            cases.extend([
                ("direction", self.form("2024-04-01", "15", other, "其他")),
                ("occurred_on", {**form, "occurred_on": tomorrow}),
                ("occurred_on", {**form, "occurred_on": "2024-02-30"}),
                ("amount_yuan", {**form, "amount_yuan": "1.234"}),
                ("category_id", {**form, "category_id": self.categories[other, "其他"]}),
                ("channel_id", {**form, "channel_id": 99999}),
            ])
            for field, data in cases:
                with self.subTest(direction=direction, field=field):
                    response = self.client.put(path, json=data)
                    self.assertEqual(response.status_code, 422)
                    self.assertEqual(response.json["error"]["code"], "INVALID_FIELD")
                    self.assertEqual(response.json["error"]["field"], field)
            broken = self.client.put(path, data="{", content_type="application/json")
            self.assertEqual(broken.status_code, 400)
            self.assertEqual(broken.json["error"]["code"], "INVALID_JSON")
            self.assertEqual(self.entries("2024-03"), before)
            self.assertEqual(self.entries("2024-04"), [])

    def test_failed_cross_month_edit_rolls_back_then_retry_persists(self):
        entry_id = self.save(self.form("2024-03-31", "12.50"))
        before = self.entries("2024-03")
        path = f"{ENTRIES}/{entry_id}"
        updated = self.form("2024-04-01", "15.00")
        with self.app.app_context():
            get_db().execute("""
                CREATE TRIGGER fail_edit AFTER UPDATE ON entries
                BEGIN
                    SELECT RAISE(FAIL, 'private storage details');
                END
            """)
        response = self.client.put(path, json=updated)
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json["error"]["code"], "STORAGE_ERROR")
        self.assertNotIn("private storage details", response.get_data(as_text=True))
        self.client = create_app(self.config).test_client()
        self.assertEqual(self.entries("2024-03"), before)
        self.assertEqual(self.entries("2024-04"), [])
        with self.app.app_context():
            get_db().execute("DROP TRIGGER fail_edit")
        self.assert_changed(self.client.put(path, json=updated), entry_id, ["2024-03", "2024-04"])
        self.client = create_app(self.config).test_client()
        self.assertEqual(self.entries("2024-03"), [])
        row, = self.entries("2024-04")
        self.assertEqual((row["id"], row["amount_cents"]), (entry_id, 1500))

    def test_failed_delete_preserves_original_after_restart(self):
        entry_id = self.save(self.form("2024-03-31", "600", "income", "兼职"))
        before = self.entries("2024-03")
        with self.app.app_context():
            get_db().execute("""
                CREATE TRIGGER fail_delete AFTER DELETE ON entries
                BEGIN
                    SELECT RAISE(FAIL, 'private storage details');
                END
            """)
        response = self.client.delete(f"{ENTRIES}/{entry_id}")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json["error"]["code"], "STORAGE_ERROR")
        self.assertNotIn("private storage details", response.get_data(as_text=True))
        self.client = create_app(self.config).test_client()
        self.assertEqual(self.entries("2024-03"), before)
