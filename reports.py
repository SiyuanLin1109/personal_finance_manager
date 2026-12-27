"""从所选月的同一份收支明细生成月报，金额单位为整数分。"""

from calendar import monthrange


def build_month_report(month: str, entries: list[dict], limit_cents: int) -> dict:
    """遍历当月明细一次，逐笔判断小额支出，同时按日和类别汇总。"""
    year, number = map(int, month.split("-"))
    days = monthrange(year, number)[1]
    daily_expense_cents = [0] * days
    income_cents = 0
    expense_cents = 0
    small_count = 0
    small_amount_cents = 0
    categories = {}

    for entry in entries:
        amount = entry["amount_cents"]
        if entry["direction"] == "income":
            income_cents += amount
            continue

        expense_cents += amount
        if amount < limit_cents:
            small_count += 1
            small_amount_cents += amount

        day = int(entry["occurred_on"][-2:])
        daily_expense_cents[day - 1] += amount

        category_id = entry["category_id"]
        if category_id not in categories:
            categories[category_id] = {
                "category_id": category_id,
                "category_name": entry["category_name"],
                "amount_cents": 0,
            }
        categories[category_id]["amount_cents"] += amount

    by_category = sorted(
        categories.values(), key=lambda item: (-item["amount_cents"], item["category_id"])
    )
    # 只有实际支出的类别才进入列表。无支出时列表为空，不计算占比。
    for item in by_category:
        item["category_share"] = item["amount_cents"] * 100 / expense_cents

    return {
        "month": month,
        "entries": entries,
        "summary": {
            "income_cents": income_cents,
            "expense_cents": expense_cents,
            "balance_cents": income_cents - expense_cents,
        },
        "has_expense": expense_cents > 0,
        "daily_expense_cents": daily_expense_cents,
        "by_category": by_category,
        "small": {
            "limit_cents": limit_cents,
            "count": small_count,
            "amount_cents": small_amount_cents,
        },
    }
