"""按月读写整组预算。额度使用整数分，只允许分配给支出类别。"""

import sqlite3
from collections import defaultdict

from reports import build_budget_progress, month_bounds
from validation import ValidationError, parse_amount_cents, validate_category_id


class BudgetExceeded(ValueError):
    """分类额度合计超过拟保存的总额。"""

    def __init__(self, excess_cents: int):
        self.excess_cents = excess_cents
        yuan, cents = divmod(excess_cents, 100)
        super().__init__(f"分类预算合计超出总预算 {yuan}.{cents:02d} 元")


def _validate_budget(connection: sqlite3.Connection, data: dict) -> tuple[int, dict[int, int]]:
    total = parse_amount_cents(data.get("total_yuan"), "total_yuan")
    categories = data.get("categories")
    # 只有显式提交空数组才清空全部分项，缺少数组时拒绝整组变更。
    if not isinstance(categories, list):
        raise ValidationError("categories", "请提交完整的分类预算数组")

    amounts = {}
    for index, item in enumerate(categories):
        path = f"categories[{index}]"
        if not isinstance(item, dict):
            raise ValidationError(path, "请填写分类预算")
        field = f"{path}.category_id"
        category_id = validate_category_id(connection, item.get("category_id"), "expense", field)
        if category_id in amounts:
            raise ValidationError(field, "同一支出类别只能设置一项额度")
        amounts[category_id] = parse_amount_cents(item.get("amount_yuan"), f"{path}.amount_yuan")

    excess = sum(amounts.values()) - total
    if excess > 0:
        raise BudgetExceeded(excess)
    return total, amounts


def query_budget(connection: sqlite3.Connection, month: str) -> dict | None:
    """只读指定月的额度，区分未设预算和已设总额但没有分项。"""
    row = connection.execute(
        "SELECT total_cents FROM monthly_budgets WHERE month = ?", (month,)
    ).fetchone()
    if row is None:
        return None

    categories = connection.execute(
        """
        SELECT b.category_id, c.name AS category_name, b.amount_cents
        FROM category_budgets AS b
        JOIN categories AS c ON c.id = b.category_id AND c.direction = b.direction
        WHERE b.month = ?
        ORDER BY b.category_id
        """,
        (month,),
    )
    return {
        "total": {"amount_cents": row["total_cents"]},
        "categories": [dict(item) for item in categories],
    }


def load_month_budget(connection: sqlite3.Connection, month: str) -> dict | None:
    """在月报的写事务内沿用额度。已有总额即为完整配置，空分项也保留。"""
    # YYYY-MM 可直接按时间排序。优先取当月，否则从最近的更早月份开始。
    source = connection.execute(
        "SELECT month FROM monthly_budgets WHERE month <= ? ORDER BY month DESC LIMIT 1",
        (month,),
    ).fetchone()
    if source is None:
        return None

    previous = source["month"]
    budget = query_budget(connection, previous)
    while previous < month:
        # 月份范围的排他上界是次月首日，包含 12 月跨年的情形。
        current = month_bounds(previous)["end"][:7]
        existing = query_budget(connection, current)
        if existing is None:
            connection.execute(
                """
                INSERT INTO monthly_budgets(month, total_cents)
                SELECT ?, total_cents FROM monthly_budgets WHERE month = ?
                """,
                (current, previous),
            )
            connection.execute(
                """
                INSERT INTO category_budgets(month, category_id, amount_cents)
                SELECT ?, category_id, amount_cents FROM category_budgets WHERE month = ?
                """,
                (current, previous),
            )
            existing = query_budget(connection, current)
            if existing != budget:
                raise sqlite3.DatabaseError("预算沿用不完整")
        previous, budget = current, existing
    return budget


def _month_spending(connection: sqlite3.Connection, month: str) -> dict[int, int]:
    """保存预算只需类别和金额。用 Python 整数累加，避免 SQLite 的 SUM 溢出。"""
    rows = connection.execute(
        """
        SELECT category_id, amount_cents FROM entries
        WHERE occurred_on >= :start AND occurred_on < :end AND direction = 'expense'
        """,
        month_bounds(month),
    )
    spent = defaultdict(int)
    for row in rows:
        spent[row["category_id"]] += row["amount_cents"]
    return spent


def save_budget(connection: sqlite3.Connection, month: str, data: dict) -> dict:
    """在同一写事务内校验并替换指定月的完整配置，失败时保留原组。"""
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        total, amounts = _validate_budget(connection, data)
        connection.execute(
            """
            INSERT INTO monthly_budgets(month, total_cents) VALUES (?, ?)
            ON CONFLICT(month) DO UPDATE SET total_cents = excluded.total_cents
            """,
            (month, total),
        )
        connection.execute("DELETE FROM category_budgets WHERE month = ?", (month,))
        connection.executemany(
            "INSERT INTO category_budgets(month, category_id, amount_cents) VALUES (?, ?, ?)",
            [(month, category_id, cents) for category_id, cents in amounts.items()],
        )
        budget = query_budget(connection, month)
        if budget is None or budget["total"]["amount_cents"] != total:
            raise sqlite3.DatabaseError("总预算写入异常")
        saved = {item["category_id"]: item["amount_cents"] for item in budget["categories"]}
        if saved != amounts:
            raise sqlite3.DatabaseError("分类预算写入异常")
        progress = build_budget_progress(budget, _month_spending(connection, month))
    return progress
