"""首页结构及本机资源检查。图表和表单交互另在浏览器验证。"""

import unittest
from datetime import date
from html.parser import HTMLParser
from unittest.mock import patch

from app import create_app


class HomeParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = set()
        self.by_id = {}
        self.directions = []
        self.actions = {}

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if "id" in attributes:
            self.by_id[attributes["id"]] = attributes
        if tag == "input" and attributes.get("name") == "direction":
            self.directions.append(attributes)
        if tag == "button" and "data-action" in attributes:
            self.actions[attributes["data-action"]] = attributes
        for name, value in attrs:
            if name in ("src", "href"):
                self.urls.add(value)


class HomeTests(unittest.TestCase):
    def setUp(self):
        app = create_app({"TESTING": True, "DATABASE": ":memory:"})
        self.client = app.test_client()
        self.page = HomeParser()
        self.page.feed(self.client.get("/").text)

    @patch("app.date")
    def test_month_uses_local_date_on_each_request(self, local_date):
        for today in (date(2026, 12, 31), date(2027, 1, 1), date(2024, 2, 29)):
            with self.subTest(today=today):
                local_date.today.return_value = today
                page = self.client.get("/")
                self.assertEqual(page.status_code, 200)
                self.assertIn(f'datetime="{today:%Y-%m}"', page.text)
                self.assertIn(f"{today.year} 年 {today.month} 月", page.text)

    def test_entry_dialog_and_default_direction(self):
        self.assertNotIn("disabled", self.page.by_id["add-entry"])
        self.assertIn(self.page.by_id["entry-dialog"]["aria-labelledby"], self.page.by_id)
        choices = self.page.directions
        self.assertEqual([item["value"] for item in choices], ["expense", "income"])
        self.assertEqual([item["value"] for item in choices if "checked" in item], ["expense"])

    def test_required_entry_fields_have_error_targets(self):
        for field_id, name in (
            ("amount", "amount_yuan"), ("occurred-on", "occurred_on"),
            ("category", "category_id"), ("channel", "channel_id"),
        ):
            with self.subTest(name=name):
                field = self.page.by_id[field_id]
                self.assertEqual(field["name"], name)
                self.assertIn("required", field)
                self.assertIn(field["aria-describedby"], self.page.by_id)
        self.assertEqual(self.page.by_id["amount"]["type"], "text")
        self.assertEqual(self.page.by_id["occurred-on"]["type"], "date")

    def test_add_option_buttons_do_not_submit_entry(self):
        for target in ("category", "channel"):
            with self.subTest(target=target):
                button = self.page.by_id[f"add-{target}"]
                self.assertEqual(button["type"], "button")
                self.assertEqual(button["aria-haspopup"], "dialog")
                self.assertIn(f"{target}-label", button["aria-labelledby"].split())

    def test_option_dialog_name_and_error_feedback(self):
        controls = self.page.by_id
        dialog = controls["option-dialog"]
        self.assertIn(dialog["aria-labelledby"], controls)
        self.assertIn(dialog["aria-describedby"], controls)
        field = controls["option-name"]
        self.assertEqual(field["name"], "name")
        self.assertIn("required", field)
        self.assertEqual(controls[field["aria-describedby"]]["role"], "alert")
        self.assertEqual(controls["cancel-option"]["type"], "button")
        self.assertEqual(controls["save-option"]["type"], "submit")

    def test_entry_save_and_reload_are_separate_actions(self):
        controls = self.page.by_id
        self.assertEqual(controls["save-entry"]["type"], "submit")
        self.assertIn("disabled", controls["save-entry"])
        self.assertEqual(controls["reload-entries"]["type"], "button")
        self.assertIn("hidden", controls["reload-entries"])
        self.assertEqual(controls["ledger-status"]["role"], "status")
        self.assertEqual(controls["entry-list"]["aria-busy"], "true")

    def test_entry_actions_open_dialogs_without_submitting(self):
        self.assertIn("entry-actions", self.page.by_id)
        self.assertEqual(set(self.page.actions), {"edit", "delete"})
        for button in self.page.actions.values():
            self.assertEqual(button["type"], "button")
            self.assertEqual(button["aria-haspopup"], "dialog")

    def test_delete_dialog_describes_target_and_defaults_to_cancel(self):
        controls = self.page.by_id
        dialog = controls["delete-dialog"]
        self.assertIn(dialog["aria-labelledby"], controls)
        self.assertEqual(dialog["aria-describedby"].split(), ["delete-details", "delete-amount"])
        for target in dialog["aria-describedby"].split():
            self.assertIn(target, controls)
        self.assertEqual(controls["delete-error"]["role"], "alert")
        self.assertIn("autofocus", controls["cancel-delete"])
        self.assertNotIn("autofocus", controls["confirm-delete"])
        self.assertEqual(controls["confirm-delete"]["type"], "button")

    def test_month_and_entry_modules_share_local_details_script(self):
        for name in ("month", "entry"):
            response = self.client.get(f"/static/js/{name}.js")
            self.addCleanup(response.close)
            self.assertIn("./details.js", response.text)
        details = self.client.get("/static/js/details.js")
        self.addCleanup(details.close)
        self.assertEqual(details.status_code, 200)
        self.assertIn(details.mimetype, ("text/javascript", "application/javascript"))

    def test_monthly_summary_and_small_expense_controls(self):
        controls = self.page.by_id
        for field in ("monthly-income", "monthly-expense", "monthly-balance",
                      "small-count", "small-total", "small-limit"):
            self.assertIn(field, controls)
        self.assertEqual(controls["adjust-limit"]["aria-haspopup"], "dialog")
        self.assertIn("disabled", controls["adjust-limit"])
        module = self.client.get("/static/js/summary.js")
        self.addCleanup(module.close)
        self.assertEqual(module.status_code, 200)
        self.assertIn("./money.js", module.text)
        self.assertNotIn("/api/month-view", module.text)

    def test_limit_dialog_has_scope_hint_and_field_error(self):
        controls = self.page.by_id
        dialog = controls["limit-dialog"]
        self.assertIn(dialog["aria-labelledby"], controls)
        self.assertEqual(dialog["aria-describedby"], "limit-hint")
        self.assertIn("所有月份的小额消费都会按新上限重新统计", self.client.get("/").text)
        field = controls["limit-yuan"]
        self.assertEqual(field["name"], "limit_yuan")
        self.assertEqual(field["type"], "text")
        self.assertEqual(field["inputmode"], "decimal")
        self.assertIn("required", field)
        self.assertEqual(controls[field["aria-describedby"]]["role"], "alert")
        self.assertEqual(controls["cancel-limit"]["type"], "button")
        self.assertEqual(controls["save-limit"]["type"], "submit")

    def test_chart_containers_and_text_legend(self):
        controls = self.page.by_id
        self.assertEqual(controls["daily-chart"]["role"], "img")
        self.assertIn("每日支出", controls["daily-chart"]["aria-label"])
        self.assertEqual(controls["category-chart"]["aria-hidden"], "true")
        self.assertIn("占比", controls["category-legend"]["aria-label"])
        self.assertNotIn("图暂未开放", self.client.get("/").text)

    def test_loading_month_does_not_claim_an_empty_ledger(self):
        controls = self.page.by_id
        self.assertEqual(controls["month-report"]["aria-busy"], "true")
        self.assertIn("hidden", controls["daily-chart"])
        self.assertIn("hidden", controls["small-note"])
        self.assertNotIn("disabled", controls["add-entry"])
        html = self.client.get("/").text
        self.assertEqual(html.count("正在加载图表…"), 2)
        self.assertNotIn("本月暂无消费记录", html)
        self.assertNotIn("本月暂无收支记录", html)

    def test_budget_state_waits_for_selected_month(self):
        controls = self.page.by_id
        self.assertIn("budget-status", controls)
        self.assertIn("hidden", controls["budget-progress"])
        for name in ("set-budget", "adjust-budget"):
            self.assertIn("hidden", controls[name])
            self.assertEqual(controls[name]["aria-haspopup"], "dialog")
            self.assertNotIn("disabled", controls[name])
        self.assertNotIn("未设置预算", self.client.get("/").text)

    def test_budget_table_has_units_and_a_separate_usage_label(self):
        controls = self.page.by_id
        for name in ("budget-title", "budget-rows", "budget-row"):
            self.assertIn(name, controls)
        html = self.client.get("/").text
        self.assertIn('<table aria-labelledby="budget-title">', html)
        for heading in ("预算项", "已用 / 额度（元）", "剩余（元）", "使用率"):
            self.assertIn(f'<th scope="col">{heading}</th>', html)
        self.assertIn('<th scope="row">', html)
        self.assertIn('<progress max="100">', html)
        self.assertIn('class="budget-badge"', html)

    def test_budget_dialog_describes_month_total_and_category_errors(self):
        controls = self.page.by_id
        dialog = controls["budget-dialog"]
        self.assertEqual(dialog["aria-labelledby"].split(), ["budget-heading", "budget-month"])
        for target in dialog["aria-labelledby"].split():
            self.assertIn(target, controls)
        total = controls["total-yuan"]
        self.assertEqual(total["name"], "total_yuan")
        self.assertEqual(total["inputmode"], "decimal")
        self.assertEqual(total["type"], "text")
        self.assertIn("required", total)
        self.assertEqual(controls[total["aria-describedby"]]["role"], "alert")
        self.assertIn("budget-categories", controls)
        self.assertIn("budget-category", controls)
        self.assertIn("留空或清空", self.client.get("/").text)
        self.assertEqual(controls["budget-error"]["role"], "alert")

    def test_budget_save_waits_for_options_and_uses_shared_reload(self):
        controls = self.page.by_id
        self.assertEqual(controls["save-budget"]["type"], "submit")
        self.assertIn("disabled", controls["save-budget"])
        for name in ("retry-budget", "cancel-budget"):
            self.assertEqual(controls[name]["type"], "button")
        self.assertIn("hidden", controls["retry-budget"])
        module = self.client.get("/static/js/budget.js")
        self.addCleanup(module.close)
        self.assertEqual(module.status_code, 200)
        self.assertIn("./money.js", module.text)
        self.assertNotIn("/api/month-view", module.text)
        details = self.client.get("/static/js/details.js")
        self.addCleanup(details.close)
        self.assertIn("./budget.js", details.text)

    def test_charts_use_local_modules_and_the_existing_month_request(self):
        modules = {}
        for name in ("details", "charts", "money"):
            response = self.client.get(f"/static/js/{name}.js")
            self.addCleanup(response.close)
            self.assertEqual(response.status_code, 200)
            self.assertIn(response.mimetype, ("text/javascript", "application/javascript"))
            modules[name] = response.text
        self.assertIn("./charts.js", modules["details"])
        self.assertIn("./money.js", modules["charts"])
        self.assertIn("/api/month-view", modules["details"])
        self.assertNotIn("fetch(", modules["charts"])

    def test_local_resources(self):
        self.assertIn("/static/vendor/echarts/echarts.min.js", self.page.urls)
        self.assertIn("/static/css/ledger.css", self.page.urls)
        self.assertIn("/static/js/month.js", self.page.urls)
        self.assertIn("/static/js/entry.js", self.page.urls)
        for url in self.page.urls:
            with self.subTest(url=url):
                self.assertTrue(url.startswith("/static/"))
                response = self.client.get(url)
                self.addCleanup(response.close)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.data)
