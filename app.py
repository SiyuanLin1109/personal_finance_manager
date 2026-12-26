"""个人记账与消费分析系统的本机入口。"""

from flask import Flask

import db


def index() -> str:
    """T02 仅提供本机服务的访问入口。"""
    return """<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="utf-8">
    <title>个人记账与消费分析系统</title>
  </head>
  <body>
    <h1>个人记账与消费分析系统</h1>
    <p>本机服务已启动，账本已就绪。</p>
  </body>
</html>"""


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    if test_config is not None:
        app.config.update(test_config)
    db.init_app(app)
    app.add_url_rule("/", view_func=index)
    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000, debug=False)
