"""本机 SQLite 账本的初始化和连接管理。"""

import sqlite3
from pathlib import Path

from flask import Flask, current_app, g


LEDGER_PATH = Path(__file__).resolve().parent / "instance" / "ledger.sqlite3"


def get_db() -> sqlite3.Connection:
    """同一个 Flask 应用上下文内复用连接。"""
    if "db" not in g:
        connection = sqlite3.connect(current_app.config["DATABASE"])
        g.db = connection
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        if connection.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            raise RuntimeError("无法启用 SQLite 外键约束。")
    return g.db


def close_db(error: BaseException | None = None) -> None:
    """请求或初始化结束时关闭连接，未提交的修改由 SQLite 回滚。"""
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def init_app(app: Flask) -> None:
    """启动时打开或创建空账本，不改写已有数据库。"""
    app.config.setdefault("DATABASE", LEDGER_PATH)
    app.teardown_appcontext(close_db)
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    with app.app_context():
        # 读取 SQLite 元数据，确认账本可读，无需创建业务表。
        get_db().execute("PRAGMA schema_version").fetchone()
