"""T16 月预算整组读写、清空分项与回滚。每项使用独立临时账本。"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from app import create_app
from db import get_db


MONTH = "2024-01"
URL = f"/api/budgets/{MONTH}"


def item(category_id, amount):
    return {"category_id": category_id, "amount_yuan": amount}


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
        self.income = options["categories"]["income"][0]["id"]
        self.channel = options["channels"][0]["id"]

    def restart(self):
        self.client = create_app(self.config).test_client()

    def view(self, month=MONTH):
        response = self.client.post("/api/month-view", json={"month": month})
        self.assertEqual(response.status_code, 200)
        return response.json["data"]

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

    def record_meal(self, amount):
        response = self.client.post("/api/entries", json={
            "direction": "expense", "occurred_on": "2024-01-05", "amount_yuan": amount,
            "category_id": self.meal, "channel_id": self.channel,
        })
        self.assertEqual(response.status_code, 201)

    def test_unset_then_total_only_survives_restart(self):
        self.record_meal("1800")
        before = self.view()
        self.assertIsNone(before["budget"])
        budget = self.save("3000", [])
        self.assertEqual(budget, {"total": {"amount_cents": 300000}, "categories": []})
        self.restart()
        self.assertEqual(self.view(), {**before, "budget": budget})

    def test_preset_and_custom_expense_categories(self):
        response = self.client.post("/api/categories", json={"direction": "expense", "name": "学习"})
        study = response.json["data"]["id"]
        budget = self.save("3000", [item(study, "300"), item(self.meal, "1200")])
        self.assertEqual(budget["categories"], [
            {"category_id": self.meal, "category_name": "餐饮", "amount_cents": 120000},
            {"category_id": study, "category_name": "学习", "amount_cents": 30000},
        ])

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
        original = self.save("3000", [item(self.meal, "1200"), item(self.travel, "300")])
        self.record_meal("12")
        before = self.view()
        self.invalid({"total_yuan": "3000", "categories": [item(self.meal, "0")]},
                     "categories[0].amount_yuan")
        self.assertEqual(self.view(), before)
        remaining = self.save("3000", [item(self.travel, "300")])
        self.assertEqual(remaining["categories"], [
            {"category_id": self.travel, "category_name": "交通", "amount_cents": 30000},
        ])
        self.restart()
        self.assertEqual(self.view(), {**before, "budget": remaining})
        self.save("3000", [])
        self.restart()
        self.assertEqual(self.view(), {
            **before, "budget": {"total": original["total"], "categories": []},
        })
        self.assertEqual(self.view("2023-12")["budget"], other)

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
