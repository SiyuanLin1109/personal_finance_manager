"""星球账本扩展。账户复用原有渠道，转账与储蓄标记独立于收支流水。"""

import re
import sqlite3
from calendar import monthrange
from collections import defaultdict
from datetime import date

from flask import Blueprint, request

from db import get_db
from reports import month_bounds
from validation import (
    ValidationError, parse_amount_cents, validate_category_id, validate_channel_id,
    validate_direction, validate_id, validate_month, validate_occurred_on, validate_option_name,
)

orbit = Blueprint("orbit", __name__)


def body():
    data = request.get_json()
    if not isinstance(data, dict):
        raise ValidationError(None, "请提交 JSON 对象")
    return data


def save_title(db, entry_id, data):
    if "title" not in data:
        return
    title = data["title"]
    if not isinstance(title, str) or len(title) > 80:
        raise ValidationError("title", "交易名称最多 80 个字")
    if title.strip():
        db.execute("INSERT OR REPLACE INTO entry_titles VALUES (?, ?)",
                   (entry_id, validate_option_name(title)))
    else:
        db.execute("DELETE FROM entry_titles WHERE entry_id=?", (entry_id,))


def require_row(cursor):
    row = cursor.fetchone()
    if row is None:
        raise ValidationError("id", "记录不存在，请刷新页面")
    return row


def bills_for(db, month):
    last = monthrange(*map(int, month.split("-")))[1]
    records = db.execute("""
        SELECT b.*, p.entry_id FROM bills b
        LEFT JOIN bill_payments p ON b.id=p.bill_id AND p.month=?
        WHERE b.start_month<=? ORDER BY b.day, b.id
    """, (month, month))
    return [dict(row, due=f"{month}-{min(row['day'], last):02d}") for row in records]


def workspace(db, report):
    """在原月报事务内取快照。按分累计，避免 SQLite SUM 溢出。"""
    month = report["month"]
    bounds = month_bounds(month)
    accounts = {}
    for row in db.execute("""
        SELECT c.id, c.name, coalesce(a.opening_cents,0) opening_cents, coalesce(a.suffix,'') suffix
        FROM channels c LEFT JOIN account_details a ON c.id=a.channel_id ORDER BY c.id
    """):
        accounts[row["id"]] = dict(row, balance=row["opening_cents"], income=0, expense=0, moved=0)

    year, number = map(int, month.split("-"))
    index = year * 12 + number - 1
    history = {}
    for i in range(max(12, index - 11), index + 1):
        key = f"{i // 12:04d}-{i % 12 + 1:02d}"
        history[key] = {"month": key, "income": 0, "expense": 0}

    changes = defaultdict(int)
    opening = sum(a["balance"] for a in accounts.values())
    first = next(iter(history))
    for row in db.execute("""
        SELECT occurred_on, channel_id, amount_cents, direction
        FROM entries WHERE occurred_on < :end
    """, bounds):
        day, channel, cents, direction = row
        delta = cents if direction == "income" else -cents
        accounts[channel]["balance"] += delta
        if day[:7] == month:
            accounts[channel][direction] += cents
        if day[:7] < first:
            opening += delta
        else:
            history[day[:7]][direction] += cents
            changes[day] += delta

    transfers = []
    for row in db.execute("SELECT * FROM transfers WHERE occurred_on < :end ORDER BY occurred_on DESC, id DESC", bounds):
        current = row["occurred_on"][:7] == month
        for field, sign in (("source_id", -1), ("destination_id", 1)):
            account = accounts[row[field]]
            account["balance"] += sign * row["amount_cents"]
            if current:
                account["moved"] += sign * row["amount_cents"]
        if current:
            transfers.append(dict(row))

    metadata = {row["id"]: row for row in db.execute("""
        SELECT e.id, t.title, p.bill_id FROM entries e
        LEFT JOIN entry_titles t ON t.entry_id=e.id
        LEFT JOIN bill_payments p ON p.entry_id=e.id
        WHERE occurred_on >= :start AND occurred_on < :end
    """, bounds)}
    for entry in report["entries"]:
        entry.update(metadata[entry["id"]])

    goals = {row["id"]: dict(row, saved=0) for row in db.execute("SELECT * FROM goals ORDER BY id")}
    deposits = []
    for row in db.execute("SELECT * FROM deposits ORDER BY occurred_on DESC, id DESC"):
        goals[row["goal_id"]]["saved"] += row["amount_cents"]
        deposits.append(dict(row))

    return {
        "accounts": list(accounts.values()), "transfers": transfers,
        "opening": opening, "history": list(history.values()), "changes": changes,
        "goals": list(goals.values()), "deposits": deposits, "bills": bills_for(db, month),
        "prefs": dict(db.execute("SELECT * FROM preferences").fetchone()),
    }


@orbit.post("/accounts")
@orbit.put("/accounts/<int:account_id>")
def account(account_id=None):
    data = body()
    suffix = data.get("suffix", "")
    if not isinstance(suffix, str) or not re.fullmatch(r"(?:[0-9]{4})?", suffix):
        raise ValidationError("suffix", "请输入卡号末四位，或留空")
    value = data.get("opening_yuan", "0")
    if not isinstance(value, str) or not re.fullmatch(r"-?[0-9]+(?:\.[0-9]{1,2})?", value):
        raise ValidationError("opening_yuan", "期初余额最多两位小数")
    cents = 0
    if value.strip("-0."):
        cents = parse_amount_cents(value.removeprefix("-"), "opening_yuan")
        if value.startswith("-"):
            cents = -cents
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        if account_id is None:
            name = validate_option_name(data.get("name"))
            try:
                account_id = db.execute("INSERT INTO channels(name) VALUES (?)", (name,)).lastrowid
            except sqlite3.IntegrityError:
                raise ValidationError("name", "账户名称已存在") from None
        else:
            validate_channel_id(db, account_id)
        db.execute("INSERT OR REPLACE INTO account_details VALUES (?, ?, ?)", (account_id, cents, suffix))
    return {"ok": True, "data": {"id": account_id}}


@orbit.post("/transfers")
def transfer():
    data = body()
    with get_db() as db:
        source = validate_channel_id(db, data.get("source_id"))
        target = validate_channel_id(db, data.get("destination_id"))
        if source == target:
            raise ValidationError("destination_id", "请选择两个不同的账户")
        db.execute("""INSERT INTO transfers(occurred_on, source_id, destination_id, amount_cents)
                      VALUES (?, ?, ?, ?)""",
                   (validate_occurred_on(data.get("occurred_on")), source, target,
                    parse_amount_cents(data.get("amount_yuan"))))
    return {"ok": True}


@orbit.post("/goals")
@orbit.put("/goals/<int:goal_id>")
def goal(goal_id=None):
    data = body()
    icon = data.get("icon")
    if icon not in ("travel", "camera", "shield"):
        raise ValidationError("icon", "请选择目标图案")
    values = (validate_option_name(data.get("name")), parse_amount_cents(data.get("amount_yuan")),
              validate_month(data.get("deadline")), icon)
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        if goal_id is None:
            db.execute("INSERT INTO goals(name, target_cents, deadline, icon) VALUES (?, ?, ?, ?)", values)
        else:
            validate_id(goal_id, "id")
            saved = sum(row[0] for row in db.execute("SELECT amount_cents FROM deposits WHERE goal_id=?", (goal_id,)))
            if values[1] < saved:
                raise ValidationError("amount_yuan", "目标不能低于已存金额")
            if not db.execute("UPDATE goals SET name=?, target_cents=?, deadline=?, icon=? WHERE id=?",
                              (*values, goal_id)).rowcount:
                raise ValidationError("id", "目标不存在")
    return {"ok": True}


@orbit.post("/goals/<int:goal_id>/deposits")
def deposit(goal_id):
    data = body()
    amount = parse_amount_cents(data.get("amount_yuan"))
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        target = require_row(db.execute("SELECT target_cents FROM goals WHERE id=?", (validate_id(goal_id, "id"),)))[0]
        saved = sum(row[0] for row in db.execute("SELECT amount_cents FROM deposits WHERE goal_id=?", (goal_id,)))
        if saved + amount > target:
            raise ValidationError("amount_yuan", "存入后超出目标，请调整金额")
        db.execute("INSERT INTO deposits(goal_id, channel_id, amount_cents, occurred_on) VALUES (?, ?, ?, ?)",
                   (goal_id, validate_channel_id(db, data.get("channel_id")), amount, date.today().isoformat()))
    return {"ok": True}


@orbit.post("/bills")
def bill():
    data = body()
    day = data.get("day")
    if type(day) is not int or not 1 <= day <= 31:
        raise ValidationError("day", "扣款日请填 1 至 31")
    with get_db() as db:
        db.execute("""
            INSERT INTO bills(name, amount_cents, day, start_month, channel_id, category_id)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (validate_option_name(data.get("name")), parse_amount_cents(data.get("amount_yuan")),
              day, validate_month(data.get("month")), validate_channel_id(db, data.get("channel_id")),
              validate_category_id(db, data.get("category_id"), "expense")))
    return {"ok": True}


@orbit.post("/bills/<int:bill_id>/pay")
def pay(bill_id):
    """仅在本人确认后记一笔普通支出。同一账单每月最多入账一次。"""
    month = validate_month(body().get("month"))
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        item = next((b for b in bills_for(db, month) if b["id"] == bill_id), None)
        if not item or item["entry_id"]:
            raise ValidationError("id", "账单不存在或本月已入账")
        validate_occurred_on(item["due"])
        entry_id = db.execute("""
            INSERT INTO entries(direction, occurred_on, amount_cents, category_id, channel_id)
            VALUES ('expense', :due, :amount_cents, :category_id, :channel_id)
        """, item).lastrowid
        save_title(db, entry_id, {"title": item["name"]})
        db.execute("INSERT INTO bill_payments VALUES (?, ?, ?)", (bill_id, month, entry_id))
    return {"ok": True}


@orbit.delete("/<any(bills,goals,transfers,deposits):table>/<int:record_id>")
def remove(table, record_id):
    # 表名只能来自上方路由枚举。删除周期计划时保留已经记入的支出。
    with get_db() as db:
        if not db.execute(f"DELETE FROM {table} WHERE id=?", (validate_id(record_id, "id"),)).rowcount:
            raise ValidationError("id", "记录不存在，请刷新页面")
    return {"ok": True}


@orbit.put("/preferences")
def preferences():
    data = body()
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        prefs = dict(db.execute("SELECT * FROM preferences").fetchone())
        for key, value in data.items():
            if key == "nickname":
                value = validate_option_name(value)
            elif key == "theme":
                if value not in ("light", "dark", "system"):
                    raise ValidationError(key, "无效主题")
            elif key == "direction":
                value = validate_direction(value)
            elif key == "channel_id":
                if value is not None:
                    validate_channel_id(db, value)
            elif key not in ("hide_amounts", "budget_alert", "bill_alert", "daily_alert", "weekly_alert") or type(value) is not bool:
                raise ValidationError(key, "无效的偏好设置")
            prefs[key] = value
        db.execute("""
            UPDATE preferences SET nickname=:nickname, theme=:theme, direction=:direction,
                channel_id=:channel_id, hide_amounts=:hide_amounts, budget_alert=:budget_alert,
                bill_alert=:bill_alert, daily_alert=:daily_alert, weekly_alert=:weekly_alert
            WHERE id=1
        """, prefs)
    return {"ok": True}
