"""T04 首页与本机资源检查。月份交互另在浏览器验证。"""

import unittest
from datetime import date
from html.parser import HTMLParser
from unittest.mock import patch

from app import create_app


class ResourceParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = set()

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if name in ("src", "href"):
                self.urls.add(value)


class HomeTests(unittest.TestCase):
    def setUp(self):
        app = create_app({"TESTING": True, "DATABASE": ":memory:"})
        self.client = app.test_client()

    @patch("app.date")
    def test_month_uses_local_date_on_each_request(self, local_date):
        for today in (date(2026, 12, 31), date(2027, 1, 1), date(2024, 2, 29)):
            with self.subTest(today=today):
                local_date.today.return_value = today
                page = self.client.get("/")
                self.assertEqual(page.status_code, 200)
                self.assertIn(f'datetime="{today:%Y-%m}"', page.text)
                self.assertIn(f"{today.year} 年 {today.month} 月", page.text)

    def test_local_resources(self):
        parser = ResourceParser()
        parser.feed(self.client.get("/").text)
        self.assertIn("/static/vendor/echarts/echarts.min.js", parser.urls)
        self.assertIn("/static/css/ledger.css", parser.urls)
        self.assertIn("/static/js/month.js", parser.urls)
        for url in parser.urls:
            with self.subTest(url=url):
                self.assertTrue(url.startswith("/static/"))
                response = self.client.get(url)
                self.addCleanup(response.close)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.data)
