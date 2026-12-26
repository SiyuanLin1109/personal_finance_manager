"""账本初始化信息及收支选项接口。"""

import sqlite3
from datetime import date

from flask import Blueprint, request

from db import get_db
from validation import ValidationError, validate_direction, validate_option_name


options = Blueprint("options", __name__, url_prefix="/api")


@options.errorhandler(400)
@options.errorhandler(415)
def invalid_json(error):
    return {
        "ok": False,
        "error": {"code": "INVALID_JSON", "field": None, "message": "请提交有效的 JSON 请求体"},
    }, 400


@options.errorhandler(sqlite3.Error)
def storage_error(error):
    return {
        "ok": False,
        "error": {"code": "STORAGE_ERROR", "field": None, "message": "账本读写失败，请重试"},
    }, 500


def _option_data() -> dict:
    data = request.get_json()
    if not isinstance(data, dict):
        raise ValidationError(None, "请提交包含选项字段的 JSON 对象")
    return data


@options.get("/bootstrap")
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


@options.post("/categories")
def add_category():
    data = _option_data()
    direction = validate_direction(data.get("direction"))
    name = validate_option_name(data.get("name"))
    return _insert_option(
        "INSERT INTO categories(direction, name) VALUES (:direction, :name)",
        {"direction": direction, "name": name},
    )


@options.post("/channels")
def add_channel():
    data = _option_data()
    name = validate_option_name(data.get("name"))
    return _insert_option("INSERT INTO channels(name) VALUES (:name)", {"name": name})
