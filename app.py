"""个人记账与消费分析系统的本机入口。"""

from datetime import date

from flask import Flask, render_template

import db
from ledger import ledger_api
from validation import ValidationError


def index() -> str:
    """以本机当前年月打开账本首页。"""
    return render_template("index.html", today=date.today())


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    if test_config is not None:
        app.config.update(test_config)
    db.init_app(app)
    app.add_url_rule("/", view_func=index)
    app.register_blueprint(ledger_api)

    @app.errorhandler(ValidationError)
    def invalid_field(error: ValidationError):
        return {
            "ok": False,
            "error": {
                "code": "INVALID_FIELD",
                "field": error.field,
                "message": error.message,
            },
        }, 422

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000, debug=False)
