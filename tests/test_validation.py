"""T06 金额、日期、收支引用与字段错误的边界测试。"""

import unittest
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from flask import request

from app import create_app
from db import get_db
from validation import (
    ValidationError,
    parse_amount_cents,
    validate_category_id,
    validate_entry,
    validate_month,
    validate_occurred_on,
)


class AmountTests(unittest.TestCase):
    fields = ("amount_yuan", "limit_yuan", "total_yuan", "categories[0].amount_yuan")

    def test_exact_cents(self):
        for value, expected in (
            ("0.01", 1), ("0.10", 10), ("8", 800), ("8.5", 850), ("8.50", 850),
            ("0008.05", 805), ("92233720368547758.07", 2**63 - 1),
        ):
            for field in self.fields:
                with self.subTest(value=value, field=field):
                    cents = parse_amount_cents(value, field)
                    self.assertIs(type(cents), int)
                    self.assertEqual(cents, expected)
        self.assertEqual(parse_amount_cents("0.10") + parse_amount_cents("0.20"), 30)

    def test_reject_invalid_amounts_and_keep_field_path(self):
        for field in self.fields:
            for value in (
                None, "", " ", "0", "0.00", "-1", "-0.01", "1.234", "1.000",
                "1e2", "NaN", "Infinity", ".5", "8.", " 8", "8\n", "8,00",
                "８", 8, 8.5, True, [], {}, "92233720368547758.08", "9" * 5000,
            ):
                with self.subTest(field=field, value=str(value)[:25]):
                    with self.assertRaises(ValidationError) as error:
                        parse_amount_cents(value, field)
                    self.assertEqual(error.exception.field, field)


class CalendarTests(unittest.TestCase):
    def test_accept_today_and_leap_day(self):
        for value in (date.today().isoformat(), "2024-02-29"):
            self.assertEqual(validate_occurred_on(value), value)

    def test_reject_invalid_dates_and_real_tomorrow(self):
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        for value in (
            tomorrow, "2024-02-30", "2023-02-29", "0000-01-01", "2024-13-01",
            "2024-2-09", "20240209", "2024-W01-1", "2024-01-01T00:00:00", None, 1,
        ):
            with self.subTest(value=value):
                with self.assertRaises(ValidationError) as error:
                    validate_occurred_on(value)
                self.assertEqual(error.exception.field, "occurred_on")

    def test_month_format_allows_future_months(self):
        for value in ("0001-01", "2024-02", "9999-12"):
            self.assertEqual(validate_month(value), value)
        for value in ("0000-01", "2024-00", "2024-13", "2024-2", "2024-02-01", None):
            with self.subTest(value=value):
                with self.assertRaises(ValidationError) as error:
                    validate_month(value)
                self.assertEqual(error.exception.field, "month")


class EntryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = create_app({"TESTING": True, "DATABASE": Path(temp.name) / "test.sqlite3"})
        self.context = self.app.app_context()
        self.context.push()
        self.addCleanup(self.context.pop)
        self.db = get_db()
        self.categories = dict(self.db.execute(
            "SELECT direction, id FROM categories WHERE name = '其他'"
        ))
        self.channel = self.db.execute(
            "SELECT id FROM channels WHERE name = '银行卡'"
        ).fetchone()[0]
        self.before = list(self.db.iterdump())

    def tearDown(self):
        self.assertEqual(list(self.db.iterdump()), self.before)

    def entry(self, direction):
        return {
            "direction": direction,
            "occurred_on": date.today().isoformat(),
            "amount_yuan": "0.01",
            "category_id": self.categories[direction],
            "channel_id": self.channel,
        }

    def assert_invalid(self, data, field):
        with self.assertRaises(ValidationError) as error:
            validate_entry(self.db, data)
        self.assertEqual(error.exception.field, field)

    def test_both_directions_use_correct_category_and_shared_channel(self):
        for direction in ("income", "expense"):
            data = self.entry(direction)
            original = data.copy()
            result = validate_entry(self.db, data)
            self.assertEqual(data, original)
            del original["amount_yuan"]
            self.assertEqual(result, {**original, "amount_cents": 1})

    def test_sqlite_stores_exact_integer_cents(self):
        # 仅用测试 SQL 检查校验结果与 T03 表结构的兼容性。
        try:
            for amount in ("0.01", "0.10", "0.20"):
                data = {**self.entry("expense"), "amount_yuan": amount}
                self.db.execute(
                    """
                    INSERT INTO entries(direction, occurred_on, amount_cents, category_id, channel_id)
                    VALUES (:direction, :occurred_on, :amount_cents, :category_id, :channel_id)
                    """,
                    validate_entry(self.db, data),
                )
            rows = self.db.execute("SELECT amount_cents FROM entries ORDER BY id")
            cents = [row[0] for row in rows]
            self.assertEqual(cents, [1, 10, 20])
            self.assertTrue(all(type(value) is int for value in cents))
            self.assertEqual(sum(cents[1:]), 30)
        finally:
            self.db.rollback()

    def test_required_fields_for_both_directions(self):
        for direction in ("income", "expense"):
            for field in self.entry(direction):
                with self.subTest(direction=direction, field=field):
                    data = self.entry(direction)
                    del data[field]
                    self.assert_invalid(data, field)
                    self.assert_invalid({**data, field: ""}, field)

    def test_invalid_direction_and_form(self):
        for value in ("transfer", True, [], None):
            self.assert_invalid({**self.entry("income"), "direction": value}, "direction")
        for value in (None, [], "invalid"):
            self.assert_invalid(value, None)

    def test_bad_dates_amounts_and_mismatched_categories(self):
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        for direction, other in (("income", "expense"), ("expense", "income")):
            data = self.entry(direction)
            for field, values in (
                ("occurred_on", ("2024-02-30", tomorrow)),
                ("amount_yuan", ("0", "-1", "1.234")),
                ("category_id", (self.categories[other],)),
            ):
                for value in values:
                    with self.subTest(direction=direction, field=field, value=value):
                        self.assert_invalid({**data, field: value}, field)

    def test_reject_missing_or_invalid_references(self):
        for field in ("category_id", "channel_id"):
            for value in (None, 0, -1, True, 1.0, "1", [], {}, 999999, 2**63):
                with self.subTest(field=field, value=value):
                    self.assert_invalid({**self.entry("expense"), field: value}, field)

    def test_expense_category_field_path(self):
        field = "categories[0].category_id"
        with self.assertRaises(ValidationError) as error:
            validate_category_id(self.db, self.categories["income"], "expense", field)
        self.assertEqual(error.exception.field, field)

    def test_http_error_contract(self):
        # 只在此测试实例注册入口，正式应用不增加收支接口。
        @self.app.post("/test-validation")
        def check_form():
            return validate_entry(get_db(), request.get_json())

        client = self.app.test_client()
        data = self.entry("expense")
        for field, value in (
            ("amount_yuan", "1.234"),
            ("occurred_on", "2024-02-30"),
            ("category_id", self.categories["income"]),
            ("channel_id", 999999),
        ):
            with self.subTest(field=field):
                response = client.post("/test-validation", json={**data, field: value})
                self.assertEqual(response.status_code, 422)
                self.assertFalse(response.json["ok"])
                error = response.json["error"]
                self.assertEqual(error["code"], "INVALID_FIELD")
                self.assertEqual(error["field"], field)
                if field == "amount_yuan":
                    self.assertEqual(error["message"], "金额最多保留两位小数")
