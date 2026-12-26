"""账本初始化信息、收支选项、记账与月度明细接口。"""

import sqlite3
from datetime import date

from flask import Blueprint, request

from db import get_db
from validation import (
    ValidationError,
    validate_direction,
    validate_entry,
    validate_month,
    validate_option_name,
)


ledger_api = Blueprint("ledger", __name__, url_prefix="/api")


@ledger_api.errorhandler(400)
@ledger_api.errorhandler(415)
def invalid_json(error):
    return {
        "ok": False,
        "error": {"code": "INVALID_JSON", "field": None, "message": "请提交有效的 JSON 请求体"},
    }, 400


@ledger_api.errorhandler(sqlite3.Error)
def storage_error(error):
    return {
        "ok": False,
        "error": {"code": "STORAGE_ERROR", "field": None, "message": "账本读写失败，请重试"},
    }, 500


def _request_data() -> dict:
    data = request.get_json()
    if not isinstance(data, dict):
        raise ValidationError(None, "请提交 JSON 对象")
    return data


@ledger_api.get("/bootstrap")
def bootstrap():
    connection = get_db()
    categories = {"expense": [], "income": []}
    for row in connection.execute("SELECT id, direction, name FROM categories ORDER BY id"):
        categories[row["direction"]].append({"id": row["id"], "name": row["name"]})
    channels = [dict(row) for row in connection.execute("SELECT id, name FROM channels ORDER BY id")]
    settings = connection.execute("SELECT limit_cents FROM settings WHERE id = 1").fetchone()
    if settings is None:
        raise sqlite3.DatabaseError("缺少账本设置")

    return {
        "ok": True,
        "data": {
            "today": date.today().isoformat(),
            "categories": categories,
            "channels": channels,
            "limit_cents": settings["limit_cents"],
        },
    }


def _insert_option(sql: str, values: dict):
    # 由唯一约束原子查重，避免两个请求同时通过预查询后重复写入。
    try:
        with get_db() as connection:
            cursor = connection.execute(sql, values)
    except sqlite3.IntegrityError as error:
        if error.sqlite_errorcode != sqlite3.SQLITE_CONSTRAINT_UNIQUE:
            raise
        return {
            "ok": False,
            "error": {"code": "DUPLICATE_NAME", "field": "name", "message": "该名称已存在"},
        }, 409

    return {"ok": True, "data": {"id": cursor.lastrowid, **values}}, 201


@ledger_api.post("/categories")
def add_category():
    data = _request_data()
    direction = validate_direction(data.get("direction"))
    name = validate_option_name(data.get("name"))
    return _insert_option(
        "INSERT INTO categories(direction, name) VALUES (:direction, :name)",
        {"direction": direction, "name": name},
    )


@ledger_api.post("/channels")
def add_channel():
    data = _request_data()
    name = validate_option_name(data.get("name"))
    return _insert_option("INSERT INTO channels(name) VALUES (:name)", {"name": name})


@ledger_api.post("/entries")
def add_entry():
    data = _request_data()
    with get_db() as connection:
        # 在同一写事务中检查类别和渠道并保存，提交成功后再返回编号。
        connection.execute("BEGIN IMMEDIATE")
        entry = validate_entry(connection, data)
        cursor = connection.execute(
            """
            INSERT INTO entries (direction, occurred_on, amount_cents, category_id, channel_id)
            VALUES (:direction, :occurred_on, :amount_cents, :category_id, :channel_id)
            """,
            entry,
        )

    month = entry["occurred_on"][:7]
    return {"ok": True, "data": {"id": cursor.lastrowid, "affected_months": [month]}}, 201


def query_month_entries(connection: sqlite3.Connection, month: str) -> list[dict]:
    """按已校验的年月读取全部收支，同日新录入的排在前面。"""
    year, number = map(int, month.split("-"))
    if number == 12 and year < 9999:
        end = f"{year + 1:04d}-01-01"
    else:
        # 9999-12 的排他上界仅用于文本比较，避免五位年份破坏日期排序。
        end = f"{year:04d}-{number + 1:02d}-01"

    rows = connection.execute(
        """
        SELECT e.id, e.direction, e.occurred_on, e.amount_cents,
               e.category_id, c.name AS category_name,
               e.channel_id, h.name AS channel_name
        FROM entries AS e
        JOIN categories AS c ON c.id = e.category_id AND c.direction = e.direction
        JOIN channels AS h ON h.id = e.channel_id
        WHERE e.occurred_on >= :start AND e.occurred_on < :end
        ORDER BY e.occurred_on DESC, e.id DESC
        """,
        {"start": f"{month}-01", "end": end},
    )
    return [dict(row) for row in rows]


@ledger_api.post("/month-view")
def month_view():
    month = validate_month(_request_data().get("month"))
    entries = query_month_entries(get_db(), month)
    return {"ok": True, "data": {"month": month, "entries": entries}}
