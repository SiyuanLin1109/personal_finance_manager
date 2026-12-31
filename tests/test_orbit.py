"""新版工作台接口使用独立的临时账本。"""

import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from app import create_app
from db import get_db


class OrbitTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.config = {"TESTING": True, "DATABASE": Path(folder.name) / "orbit.sqlite3"}
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        data = self.client.get("/api/bootstrap").json["data"]
        self.source, self.dest = [row["id"] for row in data["channels"][:2]]
        self.category = data["categories"]["expense"][0]["id"]
        self.entry = dict(direction="expense", amount_yuan="25.45", occurred_on="2024-02-29",
                          channel_id=self.source, category_id=self.category, title="午餐")

    def post(self, path, status=200, **data):
        response = self.client.post("/api/" + path, json=data)
        self.assertEqual(response.status_code, status, response.json)
        return response.json.get("data")

    def report(self, month="2024-02"):
        return self.post("month-view", month=month, workspace=True)

    def test_legacy_entries_and_titles(self):
        record = self.post("entries", 201, **self.entry)["id"]
        old = self.post("month-view", month="2024-02")
        self.assertNotIn("workspace", old)
        self.assertNotIn("title", old["entries"][0])
        self.assertEqual(self.report()["entries"][0]["title"], "午餐")
        path = f"/api/entries/{record}"
        self.assertEqual(self.client.put(path, json={**self.entry, "title": "晚餐"}).status_code, 200)
        self.assertEqual(self.report()["entries"][0]["title"], "晚餐")
        self.client.delete(path)
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM entry_titles").fetchone()[0], 0)
        self.post("entries", 422, **{**self.entry, "title": "a"*81})
        self.assertFalse(self.report()["entries"])

    def test_upgrade_is_additive(self):
        # 从原有六张表启动，验证旧数据保留且重复启动不会重复初始化余额。
        script = Path("schema.sql").read_text(encoding="utf8")
        legacy = script[:script.index("CREATE TABLE IF NOT EXISTS account_details")] + script[script.index("INSERT INTO categories"):]
        old_path = self.config["DATABASE"].with_name("legacy.sqlite3")
        db = sqlite3.connect(old_path)
        try:
            db.executescript(legacy)
            db.execute("INSERT INTO entries VALUES(1, 'expense', '2024-02-02', 100, ?, ?)",
                       (self.category, self.source))
            db.commit()
        finally:
            db.close()
        for _ in range(2):
            self.client = create_app({**self.config, "DATABASE": old_path}).test_client()
            data = self.report()
            self.assertEqual(data["workspace"]["accounts"][0]["balance"], -100)
            self.assertIsNone(data["entries"][0]["title"])

    def test_net_assets_and_transfers_across_months(self):
        a = self.post("accounts", name="日常", opening_yuan="100.01", suffix="0042")["id"]
        self.post("entries", 201, **self.entry)
        self.post("entries", 201, **{**self.entry, "occurred_on":"2022-01-01"})
        move = dict(source_id=a, destination_id=self.source, occurred_on="2024-02-12", amount_yuan="20")
        self.post("transfers", 422, **{**move,"source_id":self.source})
        self.post("transfers", **move)
        data = self.report()
        w = data["workspace"]
        balances = {row["id"]: row["balance"] for row in w["accounts"]}
        self.assertEqual(balances[a], 8001)
        self.assertEqual(balances[self.source], -3090)
        self.assertEqual(data["summary"]["expense_cents"], 2545)
        self.assertEqual(w["history"][-1]["expense"], 2545)
        self.assertEqual(w["opening"] + sum(w["changes"].values()), sum(balances.values()))
        self.assertEqual(self.report("2024-01")["workspace"]["accounts"][-1]["balance"], 10001)
        self.assertEqual(self.report("2024-03")["workspace"]["accounts"][-1]["balance"], 8001)
        self.client.delete("/api/transfers/" + str(w["transfers"][0]["id"]))
        self.assertEqual(self.report()["workspace"]["accounts"][-1]["balance"], 10001)

    def test_goals_never_create_expenses(self):
        goal = dict(name="旅行", amount_yuan="100", deadline="2027-10", icon="travel")
        self.post("goals", **goal)
        goal_id = self.report()["workspace"]["goals"][0]["id"]
        path = f"goals/{goal_id}/deposits"
        self.post(path, channel_id=self.source, amount_yuan="70")
        self.post(path, 422, channel_id=self.source, amount_yuan="31")
        self.assertEqual(self.report()["workspace"]["goals"][0]["saved"], 7000)
        self.assertEqual(self.client.put(f"/api/goals/{goal_id}",json={**goal,"amount_yuan":"60"}).status_code,422)
        self.assertEqual(self.report()["summary"]["expense_cents"], 0)
        self.client.delete(f"/api/goals/{goal_id}")
        self.assertFalse(self.report()["workspace"]["deposits"])

    def test_month_end_and_single_confirmation(self):
        self.post("bills", name="云存储", month="2024-02", day=31, category_id=self.category,
                  channel_id=self.source, amount_yuan="18")
        self.assertFalse(self.report("2024-01")["workspace"]["bills"])
        bill = self.report()["workspace"]["bills"][0]
        self.assertEqual(bill["due"], "2024-02-29")
        self.assertEqual(self.report("2024-04")["workspace"]["bills"][0]["due"], "2024-04-30")
        path = f"bills/{bill['id']}/pay"
        self.post(path, 422, month="9999-12")
        self.post(path, month="2024-02")
        self.post(path, 422, month="2024-02")
        data = self.report()
        self.assertEqual(data["summary"]["expense_cents"], 1800)
        self.assertIsNone(self.report("2024-03")["workspace"]["bills"][0]["entry_id"])
        entry = "/api/entries/" + str(data["entries"][0]["id"])
        self.assertEqual(self.client.put(entry, json=self.entry).status_code, 422)
        self.client.delete(entry)
        self.assertIsNone(self.report()["workspace"]["bills"][0]["entry_id"])
        self.post(path, month="2024-02")
        self.client.delete("/api/bills/" + str(bill["id"]))
        self.assertEqual(self.report()["summary"]["expense_cents"], 1800)

    def test_preference_validation_and_restart(self):
        path = "/api/preferences"
        for bad in [{"theme":"unknown"}, {"channel_id":-1}, {"hide_amounts":1}, {"id":2}]:
            self.assertEqual(self.client.put(path, json=bad).status_code, 422)
        prefs = dict(nickname="小林", theme="dark", direction="income", channel_id=self.source)
        self.assertEqual(self.client.put(path, json=prefs).status_code, 200)
        self.client = create_app(self.config).test_client()
        saved = self.report()["workspace"]["prefs"]
        self.assertEqual({key:saved[key] for key in prefs}, prefs)
