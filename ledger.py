"""账本初始化信息、收支选项、记账、小额上限、预算与月度视图接口。"""

import sqlite3
from datetime import date

from flask import Blueprint, request

from budgets import BudgetExceeded, load_month_budget, save_budget
from db import get_db
from orbit import orbit, save_title, workspace
from reports import build_month_report, month_bounds
from validation import (
    ValidationError,
    parse_amount_cents,
    validate_direction,
    validate_entry,
    validate_id,
    validate_month,
    validate_option_name,
)


ledger_api = Blueprint("ledger", __name__, url_prefix="/api")
ledger_api.register_blueprint(orbit)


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


def _small_limit_cents(connection: sqlite3.Connection) -> int:
    settings = connection.execute("SELECT limit_cents FROM settings WHERE id = 1").fetchone()
    if settings is None:
        raise sqlite3.DatabaseError("缺少账本设置")
    return settings["limit_cents"]


@ledger_api.get("/bootstrap")
def bootstrap():
    connection = get_db()
    categories = {"expense": [], "income": []}
    for row in connection.execute("SELECT id, direction, name FROM categories ORDER BY id"):
        categories[row["direction"]].append({"id": row["id"], "name": row["name"]})
    channels = [dict(row) for row in connection.execute("SELECT id, name FROM channels ORDER BY id")]

    return {
        "ok": True,
        "data": {
            "today": date.today().isoformat(),
            "categories": categories,
            "channels": channels,
            "limit_cents": _small_limit_cents(connection),
        },
    }


@ledger_api.put("/budgets/<month>")
def put_budget(month: str):
    month = validate_month(month)
    data = _request_data()
    try:
        budget = save_budget(get_db(), month, data)
    except BudgetExceeded as error:
        return {
            "ok": False,
            "error": {
                "code": "BUDGET_EXCEEDED",
                "field": "categories",
                "message": str(error),
                "excess_cents": error.excess_cents,
            },
        }, 422
    return {"ok": True, "data": {"month": month, "budget": budget}}


@ledger_api.put("/settings/small-limit")
def save_small_limit():
    """只更新全账本的上限，各月在查询时按当前值重新统计。"""
    limit_cents = parse_amount_cents(_request_data().get("limit_yuan"), "limit_yuan")
    with get_db() as connection:
        cursor = connection.execute(
            "UPDATE settings SET limit_cents = ? WHERE id = 1", (limit_cents,)
        )
        if cursor.rowcount != 1:
            raise sqlite3.DatabaseError("小额上限更新行数异常")

    return {"ok": True, "data": {"limit_cents": limit_cents, "scope": "all_months"}}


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

        save_title(connection, cursor.lastrowid, data)
    month = entry["occurred_on"][:7]
    return {"ok": True, "data": {"id": cursor.lastrowid, "affected_months": [month]}}, 201


@ledger_api.put("/entries/<entry_id>")
@ledger_api.delete("/entries/<entry_id>")
def change_entry(entry_id: str):
    """按原编号更正或删除收支，按原月、新月的顺序返回受影响月份。"""
    # 路径参数是文本。先限制十进制位数，再复用 SQLite 正整数范围校验。
    if len(entry_id) > 19 or not entry_id.isascii() or not entry_id.isdecimal():
        raise ValidationError("id", "编号必须是有效的正整数")
    record_id = validate_id(int(entry_id), "id")
    data = _request_data() if request.method == "PUT" else None

    with get_db() as connection:
        # 先取得写事务，确保读取的原月份与实际修改或删除的记录一致。
        connection.execute("BEGIN IMMEDIATE")
        original = connection.execute(
            "SELECT direction, occurred_on FROM entries WHERE id = ?", (record_id,)
        ).fetchone()
        if original is None:
            return {
                "ok": False,
                "error": {"code": "ENTRY_NOT_FOUND", "field": "id", "message": "该笔收支已不存在"},
            }, 404

        months = [original["occurred_on"][:7]]
        if request.method == "DELETE":
            cursor = connection.execute("DELETE FROM entries WHERE id = ?", (record_id,))
        else:
            if connection.execute("SELECT 1 FROM bill_payments WHERE entry_id=?", (record_id,)).fetchone():
                raise ValidationError("id", "周期账单已关联此笔支出，如需更正请先删除该笔流水")
            entry = validate_entry(connection, data)
            save_title(connection, record_id, data)
            if entry["direction"] != original["direction"]:
                raise ValidationError("direction", "更正时不能变更收支方向")
            cursor = connection.execute(
                """
                UPDATE entries
                SET occurred_on = :occurred_on, amount_cents = :amount_cents,
                    category_id = :category_id, channel_id = :channel_id
                WHERE id = :id
                """,
                {**entry, "id": record_id},
            )
            new_month = entry["occurred_on"][:7]
            if new_month != months[0]:
                months.append(new_month)

        if cursor.rowcount != 1:
            raise sqlite3.DatabaseError("收支变更行数异常")

    return {"ok": True, "data": {"id": record_id, "affected_months": months}}


def query_month_entries(connection: sqlite3.Connection, month: str) -> list[dict]:
    """按已校验的年月读取全部收支，同日新录入的排在前面。"""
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
        month_bounds(month),
    )
    return [dict(row) for row in rows]


@ledger_api.post("/month-view")
def month_view():
    data = _request_data()
    month = validate_month(data.get("month"))
    with get_db() as connection:
        # 切月可能补齐多个月份。先取得写锁，生成额度与读取月报一起提交或回滚。
        connection.execute("BEGIN IMMEDIATE")
        budget = load_month_budget(connection, month)
        entries = query_month_entries(connection, month)
        limit_cents = _small_limit_cents(connection)
        report = build_month_report(month, entries, limit_cents, budget)
        if data.get("workspace") is True:
            report["workspace"] = workspace(connection, report)
            report["options"] = bootstrap()["data"]
    return {"ok": True, "data": report}
