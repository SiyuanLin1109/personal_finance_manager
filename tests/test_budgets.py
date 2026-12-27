"""T16 整组预算读写、T20 进度与预警、T21 逐月沿用。每项使用独立临时账本。"""

import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app import create_app
from db import get_db


MONTH = "2024-01"
URL = f"/api/budgets/{MONTH}"


def item(category_id, amount):
    return {"category_id": category_id, "amount_yuan": amount}


def unused(category_id, name, cents):
    return {
        "category_id": category_id, "category_name": name, "amount_cents": cents,
        "spent_cents": 0, "remaining_cents": cents, "budget_usage": 0,
        "status": "normal", "over_cents": 0,
    }


class BudgetTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config = {"TESTING": True, "DATABASE": Path(temp.name) / "test.sqlite3"}
        self.restart()
        options = self.client.get("/api/bootstrap").json["data"]
        expenses = {c["name"]: c["id"] for c in options["categories"]["expense"]}
        self.meal = expenses["餐饮"]
        self.travel = expenses["交通"]
        self.clothing = expenses["服饰"]
        self.income = options["categories"]["income"][0]["id"]
        self.channel = options["channels"][0]["id"]

    def restart(self):
        self.client = create_app(self.config).test_client()

    def view(self, month=MONTH):
        response = self.client.post("/api/month-view", json={"month": month})
        self.assertEqual(response.status_code, 200)
        return response.json["data"]

    def stored_budgets(self):
        # 直接查库，避免为核对跳过的月份而调用月报，意外触发补齐。
        with self.client.application.app_context():
            rows = get_db().execute("""
                SELECT m.month, m.total_cents, c.category_id, c.amount_cents
                FROM monthly_budgets AS m
                LEFT JOIN category_budgets AS c ON c.month = m.month
                ORDER BY m.month, c.category_id
            """)
            return [tuple(row) for row in rows]

    def save(self, total, categories, month=MONTH):
        response = self.client.put(f"/api/budgets/{month}", json={
            "total_yuan": total, "categories": categories,
        })
        self.assertEqual(response.status_code, 200, response.text)
        budget = self.view(month)["budget"]
        self.assertEqual(response.json, {"ok": True, "data": {"month": month, "budget": budget}})
        return budget

    def invalid(self, data, field, url=URL):
        response = self.client.put(url, json=data)
        self.assertEqual(response.status_code, 422)
        self.assertFalse(response.json["ok"])
        self.assertEqual(response.json["error"]["code"], "INVALID_FIELD")
        self.assertEqual(response.json["error"]["field"], field)

    def record(self, category, amount, day="2024-01-05", direction="expense"):
        response = self.client.post("/api/entries", json={
            "direction": direction, "occurred_on": day, "amount_yuan": amount,
            "category_id": category, "channel_id": self.channel,
        })
        self.assertEqual(response.status_code, 201)
        return response.json["data"]["id"]

    def edit_expense(self, entry_id, category, amount, day="2024-01-05"):
        response = self.client.put(f"/api/entries/{entry_id}", json={
            "direction": "expense", "occurred_on": day, "amount_yuan": amount,
            "category_id": category, "channel_id": self.channel,
        })
        self.assertEqual(response.status_code, 200)

    def test_unset_then_total_only_survives_restart(self):
        self.record(self.meal, "1800")
        before = self.view()
        self.assertIsNone(before["budget"])
        budget = self.save("3000", [])
        self.assertEqual(budget, {"total": {
            "amount_cents": 300000, "spent_cents": 180000, "remaining_cents": 120000,
            "budget_usage": 60, "status": "normal", "over_cents": 0,
        }, "categories": []})
        self.restart()
        self.assertEqual(self.view(), {**before, "budget": budget})
        self.record(self.income, "500", direction="income")
        self.assertEqual(self.view()["budget"], budget)

    def test_preset_and_custom_expense_categories(self):
        response = self.client.post("/api/categories", json={"direction": "expense", "name": "学习"})
        study = response.json["data"]["id"]
        budget = self.save("3000", [item(study, "300"), item(self.meal, "1200")])
        self.assertEqual(budget["categories"], [
            unused(self.meal, "餐饮", 120000), unused(study, "学习", 30000),
        ])
        self.record(self.meal, "960")
        self.record(self.travel, "40")
        budget = self.view()["budget"]
        self.assertEqual(budget["total"]["spent_cents"], 100000)
        self.assertEqual(budget["categories"], [
            {
                "category_id": self.meal, "category_name": "餐饮", "amount_cents": 120000,
                "spent_cents": 96000, "remaining_cents": 24000, "budget_usage": 80,
                "status": "warning", "over_cents": 0,
            },
            unused(study, "学习", 30000),
        ])

    def test_existing_expenses_use_distinct_share_and_budget_denominators(self):
        self.record(self.meal, "12")
        self.record(self.travel, "28")
        budget = self.save("100", [item(self.meal, "15")])
        meal, = budget["categories"]
        report = self.view()
        shares = {row["category_id"]: row["category_share"] for row in report["by_category"]}
        self.assertEqual(shares[self.meal], 30)
        self.assertEqual(budget["total"]["budget_usage"], 40)
        self.assertEqual((meal["budget_usage"], meal["status"]), (80, "warning"))
        updated = self.save("40", [item(self.meal, "10")])
        self.assertEqual(updated["total"]["status"], "exhausted")
        self.assertEqual(updated["categories"][0]["over_cents"], 200)

    def test_total_and_category_warning_boundaries(self):
        self.save("100", [item(self.meal, "100")])
        entry_id = self.record(self.meal, "79.99")
        for cents, status in (
            (7999, "normal"), (8000, "warning"), (9999, "warning"),
            (10000, "exhausted"), (10001, "over"),
        ):
            with self.subTest(cents=cents):
                self.edit_expense(entry_id, self.meal, f"{cents // 100}.{cents % 100:02}")
                budget = self.view()["budget"]
                for row in (budget["total"], budget["categories"][0]):
                    self.assertEqual(row["spent_cents"], cents)
                    self.assertEqual(row["remaining_cents"], 10000 - cents)
                    self.assertEqual(row["budget_usage"], cents / 100)
                    self.assertEqual(row["status"], status)
                    self.assertEqual(row["over_cents"], 1 if cents == 10001 else 0)

    def test_display_rounding_does_not_trigger_warning(self):
        self.record(self.meal, "7999.99")
        budget = self.save("10000", [item(self.meal, "10000")])
        for row in (budget["total"], budget["categories"][0]):
            self.assertEqual(row["budget_usage"], 79.9999)
            self.assertEqual(row["status"], "normal")

    def test_category_overrun_and_further_spending(self):
        self.save("3000", [item(self.clothing, "500"), item(self.meal, "1000")])
        self.record(self.clothing, "550")
        budget = self.view()["budget"]
        self.assertEqual(budget["total"]["status"], "normal")
        categories = {row["category_id"]: row for row in budget["categories"]}
        self.assertEqual(categories[self.meal], unused(self.meal, "餐饮", 100000))
        self.assertEqual(categories[self.clothing], {
            "category_id": self.clothing, "category_name": "服饰", "amount_cents": 50000,
            "spent_cents": 55000, "remaining_cents": -5000, "budget_usage": 110,
            "status": "over", "over_cents": 5000,
        })
        self.record(self.travel, "2550")
        updated = self.view()["budget"]
        self.assertEqual(updated["categories"], budget["categories"])
        self.assertEqual(updated["total"], {
            "amount_cents": 300000, "spent_cents": 310000, "remaining_cents": -10000,
            "budget_usage": 310000 / 3000, "status": "over", "over_cents": 10000,
        })
        self.record(self.travel, "0.01")
        self.assertEqual(self.view()["budget"]["total"]["over_cents"], 10001)

    def test_move_change_category_and_delete_recompute_both_levels(self):
        march = self.save("100", [item(self.meal, "80")], "2024-03")
        april = self.save("100", [item(self.travel, "80")], "2024-04")
        entry_id = self.record(self.meal, "80", "2024-03-31")
        before = self.view("2024-03")["budget"]
        self.assertEqual(before["total"]["budget_usage"], 80)
        self.assertEqual(before["categories"][0]["budget_usage"], 100)
        self.edit_expense(entry_id, self.travel, "60", "2024-04-01")
        self.assertEqual(self.view("2024-03")["budget"], march)
        after = self.view("2024-04")["budget"]
        self.assertEqual(after["total"]["budget_usage"], 60)
        self.assertEqual(after["categories"][0]["budget_usage"], 75)
        self.assertEqual(self.client.delete(f"/api/entries/{entry_id}").status_code, 200)
        self.assertEqual(self.view("2024-04")["budget"], april)

    def test_large_amounts_keep_one_cent_differences(self):
        maximum = "92233720368547758.07"
        self.record(self.meal, "92233720368547758.06")
        budget = self.save(maximum, [item(self.meal, maximum)])
        self.assertEqual(budget["total"]["status"], "warning")
        self.assertEqual(budget["total"]["remaining_cents"], 1)
        self.record(self.meal, "0.02")
        budget = self.save(maximum, [item(self.meal, maximum)])
        for row in (budget["total"], budget["categories"][0]):
            self.assertEqual(row["spent_cents"], 2 ** 63)
            self.assertEqual(row["over_cents"], 1)
            self.assertEqual(row["status"], "over")

    def test_failure_reading_spending_rolls_back_budget(self):
        original = self.save("100", [item(self.meal, "40")])
        with patch("budgets._month_spending", side_effect=sqlite3.OperationalError):
            response = self.client.put(URL, json={
                "total_yuan": "200", "categories": [item(self.travel, "150")],
            })
        self.assertEqual(response.status_code, 500)
        self.restart()
        self.assertEqual(self.view()["budget"], original)

    def test_equal_allocation_and_one_cent_excess_in_both_directions(self):
        self.save("1000", [item(self.meal, "800")])
        original = self.save("1000", [item(self.meal, "800"), item(self.travel, "200")])
        for total, travel in (("1000", "200.01"), ("999.99", "200")):
            with self.subTest(total=total, travel=travel):
                response = self.client.put(URL, json={
                    "total_yuan": total, "categories": [item(self.meal, "800"), item(self.travel, travel)],
                })
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json, {"ok": False, "error": {
                    "code": "BUDGET_EXCEEDED", "field": "categories", "excess_cents": 1,
                    "message": "分类预算合计超出总预算 0.01 元",
                }})
                self.assertEqual(self.view()["budget"], original)

    def test_clear_one_then_all_keeps_total_entries_and_other_month(self):
        other = self.save("400", [item(self.meal, "100")], "2023-12")
        self.save("3000", [item(self.meal, "1200"), item(self.travel, "300")])
        self.record(self.meal, "12")
        before = self.view()
        self.invalid({"total_yuan": "3000", "categories": [item(self.meal, "0")]},
                     "categories[0].amount_yuan")
        self.assertEqual(self.view(), before)
        remaining = self.save("3000", [item(self.travel, "300")])
        self.assertEqual(remaining["categories"], [unused(self.travel, "交通", 30000)])
        self.assertEqual(remaining["total"]["spent_cents"], 1200)
        self.assertEqual(remaining["total"], before["budget"]["total"])
        self.restart()
        self.assertEqual(self.view(), {**before, "budget": remaining})
        february = self.view("2024-02")["budget"]
        self.assertEqual(february["total"]["amount_cents"], 300000)
        self.assertEqual(february["total"]["spent_cents"], 0)
        self.assertEqual(february["categories"], [unused(self.travel, "交通", 30000)])
        self.save("3000", [])
        self.restart()
        self.assertEqual(self.view(), {
            **before, "budget": {"total": before["budget"]["total"], "categories": []},
        })
        self.assertEqual(self.view("2023-12")["budget"], other)
        self.assertEqual(self.view("2024-02")["budget"], february)

    def test_no_source_and_future_budget_do_not_fill_earlier_months(self):
        self.assertIsNone(self.view()["budget"])
        self.assertEqual(self.stored_budgets(), [])
        self.save("100", [item(self.meal, "80")], "2024-04")
        self.record(self.meal, "12")
        report = self.view()
        self.assertIsNone(report["budget"])
        self.assertEqual(report["summary"]["expense_cents"], 1200)
        self.assertEqual(self.stored_budgets(), [("2024-04", 10000, self.meal, 8000)])

    def test_cross_year_copies_limits_and_keeps_january_edit_after_restart(self):
        december, january = "2024-12", "2025-01"
        items = [item(self.meal, "1200")]
        self.save("3000", items, december)
        self.record(self.meal, "100", "2024-12-31")
        original = self.view(december)["budget"]
        self.assertEqual(original["total"]["spent_cents"], 10000)
        copied = self.view(january)["budget"]
        self.assertEqual(copied["total"], {
            "amount_cents": 300000, "spent_cents": 0, "remaining_cents": 300000,
            "budget_usage": 0, "status": "normal", "over_cents": 0,
        })
        self.assertEqual(copied["categories"], [unused(self.meal, "餐饮", 120000)])
        updated = self.save("3200", items, january)
        self.restart()
        self.assertEqual(self.view(january)["budget"], updated)
        self.assertEqual(updated["total"]["amount_cents"], 320000)
        self.assertEqual(self.view(december)["budget"], original)

    def test_jump_fills_each_month_once_and_history_stays_independent(self):
        items = [item(self.meal, "1200")]
        self.save("3000", items)
        self.record(self.meal, "3100")
        self.record(self.meal, "15", "2024-02-29")
        self.record(self.meal, "8", "2024-03-01")
        march = self.view("2024-03")["budget"]
        expected = [(m, 300000, self.meal, 120000) for m in (MONTH, "2024-02", "2024-03")]
        self.assertEqual(self.stored_budgets(), expected)
        self.assertEqual(march["total"]["spent_cents"], 800)
        self.assertEqual(march["categories"][0]["over_cents"], 0)
        self.save("2500", [item(self.meal, "1000")])
        self.restart()
        for _ in range(2):
            february = self.view("2024-02")["budget"]
            self.assertEqual(february["total"]["spent_cents"], 1500)
            self.assertEqual(february["categories"][0]["spent_cents"], 1500)
            self.assertEqual(self.view("2024-03")["budget"], march)
        expected[0] = (MONTH, 250000, self.meal, 100000)
        self.assertEqual(self.stored_budgets(), expected)

    def test_nearest_budget_wins_even_after_all_categories_are_cleared(self):
        self.save("100", [item(self.meal, "70")])
        self.save("200", [item(self.travel, "20")], "2024-03")
        cleared = self.save("200", [], "2024-03")
        self.restart()
        self.assertEqual(self.view("2024-05")["budget"], cleared)
        self.assertEqual(self.stored_budgets(), [
            (MONTH, 10000, self.meal, 7000),
            ("2024-03", 20000, None, None),
            ("2024-04", 20000, None, None),
            ("2024-05", 20000, None, None),
        ])
        self.assertEqual(self.view("2024-02")["budget"], self.view()["budget"])
        self.assertEqual(self.view("2024-03")["budget"], cleared)

    def test_copy_failure_rolls_back_intermediate_months_and_retry_succeeds(self):
        original = self.save("3000", [item(self.meal, "1200"), item(self.travel, "300")])
        before = self.stored_budgets()
        with self.client.application.app_context():
            get_db().execute("""
                CREATE TRIGGER skip_item BEFORE INSERT ON category_budgets
                WHEN NEW.month = '2024-03' AND NEW.amount_cents = 30000
                BEGIN SELECT RAISE(IGNORE); END
            """)
        response = self.client.post("/api/month-view", json={"month": "2024-03"})
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json["error"]["code"], "STORAGE_ERROR")
        self.restart()
        self.assertEqual(self.stored_budgets(), before)
        with self.client.application.app_context():
            get_db().execute("DROP TRIGGER skip_item")
        self.assertEqual(self.view("2024-03")["budget"], original)
        self.assertEqual(len(self.stored_budgets()), 6)

    def test_failed_month_read_does_not_commit_copied_limits(self):
        self.save("100", [item(self.meal, "80")])
        before = self.stored_budgets()
        with patch("ledger.query_month_entries", side_effect=sqlite3.OperationalError):
            response = self.client.post("/api/month-view", json={"month": "2024-04"})
        self.assertEqual(response.status_code, 500)
        self.assertEqual(self.stored_budgets(), before)

    def test_total_and_category_amount_validation(self):
        for value in ("", "0", "-1", "1.234", "1e2", 1, True, None, "92233720368547758.08"):
            with self.subTest(value=value):
                self.invalid({"total_yuan": value, "categories": []}, "total_yuan")
                self.invalid({"total_yuan": "10", "categories": [item(self.meal, value)]},
                             "categories[0].amount_yuan")
                self.assertIsNone(self.view()["budget"])
        self.assertEqual(self.save("0.01", [])["total"]["amount_cents"], 1)
        budget = self.save("0.01", [item(self.meal, "0.01")])
        self.assertEqual(budget["categories"][0]["amount_cents"], 1)

    def test_incomplete_group_or_invalid_category_cannot_erase_existing_budget(self):
        original = self.save("100", [item(self.meal, "10")])
        self.invalid({"total_yuan": "90"}, "categories")
        self.invalid({"categories": []}, "total_yuan")
        for categories, field in (
            (None, "categories"), ({}, "categories"), ([None], "categories[0]"),
            ([{}], "categories[0].category_id"),
            ([{"category_id": self.meal}], "categories[0].amount_yuan"),
            ([item(self.income, "1")], "categories[0].category_id"),
            ([item(999999, "1")], "categories[0].category_id"),
            ([item(True, "1")], "categories[0].category_id"),
            ([item(self.meal, "1"), item(self.meal, "2")], "categories[1].category_id"),
        ):
            with self.subTest(categories=categories):
                self.invalid({"total_yuan": "90", "categories": categories}, field)
                self.assertEqual(self.view()["budget"], original)

    def test_invalid_month_and_json(self):
        data = {"total_yuan": "100", "categories": []}
        for month in ("2024-13", "0000-01", "2024-1"):
            self.invalid(data, "month", f"/api/budgets/{month}")
        self.invalid([], None)
        response = self.client.put(URL, data="{", content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json["error"]["code"], "INVALID_JSON")

    def test_failure_during_replacement_rolls_back_whole_group(self):
        original = self.save("1000", [item(self.meal, "800"), item(self.travel, "200")])
        new_items = [item(self.meal, "900"), item(self.travel, "300")]
        # 在旧项删除、第一项插入后，让第二项插入失败。
        with self.client.application.app_context():
            get_db().execute("""
                CREATE TRIGGER fail_second BEFORE INSERT ON category_budgets
                WHEN EXISTS (SELECT 1 FROM category_budgets WHERE month = NEW.month)
                BEGIN SELECT RAISE(FAIL, 'simulated failure'); END
            """)
        response = self.client.put(URL, json={"total_yuan": "1200", "categories": new_items})
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json["error"]["code"], "STORAGE_ERROR")
        self.assertNotIn("simulated failure", response.text)
        self.restart()
        self.assertEqual(self.view()["budget"], original)
        with self.client.application.app_context():
            get_db().execute("DROP TRIGGER fail_second")
        updated = self.save("1200", new_items)
        self.restart()
        self.assertEqual(self.view()["budget"], updated)
        self.assertEqual(updated["total"]["amount_cents"], 120000)
        self.assertEqual([c["amount_cents"] for c in updated["categories"]], [90000, 30000])
