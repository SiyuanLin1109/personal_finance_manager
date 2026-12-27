"""T12 月报与 T15 小额上限、逐笔统计测试。每项使用独立临时账本。"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from app import create_app
from db import get_db


SMALL_LIMIT = "/api/settings/small-limit"


class ReportTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config = {"TESTING": True, "DATABASE": Path(temp.name) / "ledger.sqlite3"}
        self.client = create_app(self.config).test_client()
        options = self.client.get("/api/bootstrap").json["data"]
        self.categories = {
            (direction, item["name"]): item["id"]
            for direction, items in options["categories"].items()
            for item in items
        }
        self.channels = {item["name"]: item["id"] for item in options["channels"]}

    def add(self, day, amount, category, channel="微信支付", direction="expense"):
        response = self.client.post("/api/entries", json={
            "direction": direction,
            "occurred_on": day,
            "amount_yuan": amount,
            "category_id": self.categories[direction, category],
            "channel_id": self.channels[channel],
        })
        self.assertEqual(response.status_code, 201)
        return response.json["data"]["id"]

    def sample_expenses(self, month):
        self.add(f"{month}-05", "8.00", "交通", "支付宝")
        self.add(f"{month}-05", "12.00", "餐饮")
        self.add(f"{month}-08", "20.00", "平台订阅", "银行卡")

    def save_limit(self, yuan, cents):
        response = self.client.put(SMALL_LIMIT, json={"limit_yuan": yuan})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {
            "ok": True, "data": {"limit_cents": cents, "scope": "all_months"},
        })
        self.assertEqual(self.client.get("/api/bootstrap").json["data"]["limit_cents"], cents)

    def report(self, month):
        response = self.client.post("/api/month-view", json={"month": month})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["ok"])
        data = response.json["data"]
        self.assertEqual(data["month"], month)
        # 每次查询都从同一响应中的明细独立复算，再分别核对逐日和分类合计。
        entries = data["entries"]
        income = sum(e["amount_cents"] for e in entries if e["direction"] == "income")
        expense = sum(e["amount_cents"] for e in entries if e["direction"] == "expense")
        self.assertEqual(data["summary"], {
            "income_cents": income, "expense_cents": expense, "balance_cents": income - expense,
        })
        self.assertIs(data["has_expense"], expense > 0)
        self.assertEqual(sum(data["daily_expense_cents"]), expense)
        self.assertEqual(sum(item["amount_cents"] for item in data["by_category"]), expense)
        return data

    def test_small_expenses_use_exact_cents(self):
        self.add("2024-03-01", "0.10", "餐饮")
        self.add("2024-03-01", "0.20", "餐饮")
        data = self.report("2024-03")
        self.assertEqual(data["summary"]["expense_cents"], 30)
        self.assertEqual(data["small"], {"limit_cents": 2000, "count": 2, "amount_cents": 30})

    def test_small_limit_is_exclusive_and_ignores_income(self):
        self.add("2024-03-01", "19.99", "餐饮")
        self.add("2024-03-01", "20.00", "餐饮")
        expected = {"limit_cents": 2000, "count": 1, "amount_cents": 1999}
        self.assertEqual(self.report("2024-03")["small"], expected)
        self.add("2024-03-01", "5.00", "兼职", direction="income")
        data = self.report("2024-03")
        self.assertEqual(data["summary"]["expense_cents"], 3999)
        self.assertEqual(data["small"], expected)

    def test_limit_change_only_recalculates_small_expenses_across_months(self):
        self.add("2024-03-31", "15.00", "餐饮")
        self.add("2024-04-01", "20.00", "交通")
        original = {month: self.report(month) for month in ("2024-03", "2024-04")}
        for yuan, limit, totals in (
            ("21.00", 2100, {"2024-03": 1500, "2024-04": 2000}),
            ("10.00", 1000, {"2024-03": 0, "2024-04": 0}),
        ):
            self.save_limit(yuan, limit)
            for month, total in totals.items():
                with self.subTest(limit=limit, month=month):
                    small = {"limit_cents": limit, "count": int(total > 0), "amount_cents": total}
                    self.assertEqual(self.report(month), {**original[month], "small": small})

    def test_invalid_limits_keep_saved_value_and_report_after_restart(self):
        self.add("2024-03-01", "8.00", "交通")
        self.save_limit("10.00", 1000)
        self.client = create_app(self.config).test_client()
        before = self.report("2024-03")
        self.assertEqual(before["small"], {"limit_cents": 1000, "count": 1, "amount_cents": 800})
        for value in (None, "", "0", "-1", "1.234", "1e2", 10, True, "92233720368547758.08"):
            with self.subTest(value=value):
                response = self.client.put(SMALL_LIMIT, json={"limit_yuan": value})
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json["error"]["code"], "INVALID_FIELD")
                self.assertEqual(response.json["error"]["field"], "limit_yuan")
                self.assertEqual(self.report("2024-03"), before)

    def test_one_cent_limit_and_empty_month(self):
        self.save_limit("0.01", 1)
        empty = {"limit_cents": 1, "count": 0, "amount_cents": 0}
        self.assertEqual(self.report("2024-03")["small"], empty)
        self.add("2024-03-01", "0.01", "交通")
        self.assertEqual(self.report("2024-03")["small"], empty)
        self.save_limit("0.02", 2)
        self.assertEqual(self.report("2024-03")["small"],
                         {"limit_cents": 2, "count": 1, "amount_cents": 1})

    def test_failed_limit_update_rolls_back(self):
        self.add("2024-03-01", "15", "餐饮")
        before = self.report("2024-03")
        with self.client.application.app_context():
            get_db().execute("""
                CREATE TRIGGER fail_limit AFTER UPDATE ON settings
                BEGIN SELECT RAISE(FAIL, 'simulated failure'); END
            """)
        response = self.client.put(SMALL_LIMIT, json={"limit_yuan": "10"})
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json["error"]["code"], "STORAGE_ERROR")
        self.assertNotIn("simulated failure", response.text)
        self.client = create_app(self.config).test_client()
        self.assertEqual(self.report("2024-03"), before)

    def test_negative_balance_then_add_income_without_carryover(self):
        self.add("2024-03-01", "1000", "工资", "银行卡", "income")
        self.add("2024-03-02", "1200", "居住")
        before = self.report("2024-03")
        self.assertEqual(before["summary"]["balance_cents"], -20000)
        self.add("2024-03-02", "300", "奖金", "银行卡", "income")
        after = self.report("2024-03")
        self.assertEqual(after["summary"], {
            "income_cents": 130000, "expense_cents": 120000, "balance_cents": 10000,
        })
        self.assertEqual(after["daily_expense_cents"], before["daily_expense_cents"])
        self.assertEqual(after["by_category"], before["by_category"])
        self.assertEqual(self.report("2024-04")["summary"]["balance_cents"], 0)

    def test_leap_february_merges_daily_expenses_and_excludes_march(self):
        self.sample_expenses("2024-02")
        self.add("2024-03-01", "1.00", "餐饮")
        data = self.report("2024-02")
        days = [0] * 29
        days[4] = days[7] = 2000
        self.assertEqual(data["daily_expense_cents"], days)
        self.assertEqual(data["summary"]["expense_cents"], 4000)
        self.assertEqual(data["small"], {"limit_cents": 2000, "count": 2, "amount_cents": 2000})
        self.assertEqual(len(data["entries"]), 3)
        self.save_limit("21", 2100)
        self.assertEqual(self.report("2024-02")["small"],
                         {"limit_cents": 2100, "count": 3, "amount_cents": 4000})

    def test_category_shares_merge_channels(self):
        self.sample_expenses("2024-02")
        data = self.report("2024-02")
        self.assertEqual(data["by_category"], [
            {
                "category_id": self.categories["expense", name],
                "category_name": name, "amount_cents": amount, "category_share": share,
            }
            for name, amount, share in (("平台订阅", 2000, 50), ("餐饮", 1200, 30), ("交通", 800, 20))
        ])
        self.add("2024-02-29", "10.00", "平台订阅", "支付宝")
        data = self.report("2024-02")
        self.assertEqual(data["summary"]["expense_cents"], 5000)
        self.assertEqual(data["daily_expense_cents"][-1], 1000)
        self.assertEqual(len(data["by_category"]), 3)
        item = data["by_category"][0]
        self.assertEqual((item["category_name"], item["amount_cents"], item["category_share"]),
                         ("平台订阅", 3000, 60))

    def test_switch_between_months_and_empty_month(self):
        self.sample_expenses("2024-05")
        self.add("2024-04-05", "6", "交通", "支付宝")
        current = self.report("2024-05")
        previous = self.report("2024-04")
        self.assertEqual(previous["daily_expense_cents"], [0] * 4 + [600] + [0] * 25)
        item, = previous["by_category"]
        self.assertEqual((item["category_name"], item["category_share"]), ("交通", 100))
        self.assertEqual(self.report("2024-05"), current)
        empty = self.report("2024-06")
        self.assertEqual(empty["entries"], [])
        self.assertEqual(empty["by_category"], [])
        self.assertEqual(empty["daily_expense_cents"], [0] * 30)
        self.assertFalse(empty["has_expense"])

    def test_delete_last_expense_keeps_income(self):
        income_id = self.add("2024-01-05", "4000", "工资", "银行卡", "income")
        original = self.report("2024-01")
        self.assertEqual(original["small"], {"limit_cents": 2000, "count": 0, "amount_cents": 0})
        self.assertEqual(original["summary"]["balance_cents"], 400000)
        self.assertEqual(original["by_category"], [])
        self.assertEqual(original["daily_expense_cents"], [0] * 31)
        expense_id = self.add("2024-01-05", "8", "交通")
        self.assertEqual(self.report("2024-01")["summary"]["balance_cents"], 399200)
        self.assertEqual(self.client.delete(f"/api/entries/{expense_id}").status_code, 200)
        data = self.report("2024-01")
        self.assertEqual(data, original)
        self.assertEqual(data["entries"][0]["id"], income_id)

    def test_custom_category_and_unrounded_percentage(self):
        response = self.client.post("/api/categories", json={"direction": "expense", "name": "学习"})
        self.assertEqual(response.status_code, 201)
        self.categories["expense", "学习"] = response.json["data"]["id"]
        self.add("2023-02-28", "0.10", "学习")
        self.add("2023-02-28", "0.20", "其他")
        self.add("2023-02-28", "2.00", "其他", "银行卡", "income")
        self.client = create_app(self.config).test_client()
        data = self.report("2023-02")
        self.assertEqual(data["daily_expense_cents"], [0] * 27 + [30])
        other, study = data["by_category"]
        self.assertEqual(other["amount_cents"], 20)
        self.assertEqual((study["category_name"], study["amount_cents"]), ("学习", 10))
        self.assertAlmostEqual(study["category_share"], 100 / 3)

    def test_cross_month_edit_recomputes_both_reports(self):
        entry_id = self.add("2024-03-31", "80", "餐饮")
        self.assertEqual(self.report("2024-03")["summary"]["expense_cents"], 8000)
        response = self.client.put(f"/api/entries/{entry_id}", json={
            "direction": "expense", "occurred_on": "2024-04-01", "amount_yuan": "60",
            "category_id": self.categories["expense", "交通"], "channel_id": self.channels["支付宝"],
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.report("2024-03")["by_category"], [])
        april = self.report("2024-04")
        self.assertEqual(april["daily_expense_cents"], [6000] + [0] * 29)
        self.assertEqual(april["by_category"][0]["category_name"], "交通")

    def test_equal_amounts_order_by_category_id(self):
        self.add("2024-12-01", "1.00", "餐饮")
        self.add("2024-12-31", "1.00", "交通")
        items = self.report("2024-12")["by_category"]
        self.assertEqual([item["category_share"] for item in items], [50, 50])
        self.assertLess(items[0]["category_id"], items[1]["category_id"])
