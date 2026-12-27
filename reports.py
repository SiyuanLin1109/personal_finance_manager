"""从所选月的同一份收支明细生成月报，金额单位为整数分。"""

from calendar import monthrange


def month_bounds(month: str) -> dict[str, str]:
    """为月报和预算保存提供相同的日期查询范围，含月初、不含次月初。"""
    year, number = map(int, month.split("-"))
    if number == 12 and year < 9999:
        end = f"{year + 1:04d}-01-01"
    else:
        # 9999-12 的排他上界仅用于文本比较，避免五位年份破坏日期排序。
        end = f"{year:04d}-{number + 1:02d}-01"
    return {"start": f"{month}-01", "end": end}


def _progress(item: dict, spent_cents: int) -> dict:
    amount = item["amount_cents"]
    # 只用整数分判断状态，避免 79.9999% 显示为 80% 时提前预警。
    if spent_cents * 100 < amount * 80:
        status = "normal"
    elif spent_cents < amount:
        status = "warning"
    elif spent_cents == amount:
        status = "exhausted"
    else:
        status = "over"

    return {
        **item,
        "spent_cents": spent_cents,
        "remaining_cents": amount - spent_cents,
        "budget_usage": spent_cents * 100 / amount,
        "status": status,
        "over_cents": max(spent_cents - amount, 0),
    }


def build_budget_progress(budget: dict, spent_by_category: dict[int, int]) -> dict:
    """总额计入全部支出，分项仅列已设额度的类别，未消费时已用为零。"""
    return {
        "total": _progress(budget["total"], sum(spent_by_category.values())),
        "categories": [
            _progress(item, spent_by_category.get(item["category_id"], 0))
            for item in budget["categories"]
        ],
    }


def build_month_report(
    month: str, entries: list[dict], limit_cents: int, budget: dict | None = None
) -> dict:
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

    if budget is not None:
        spent_by_category = {key: item["amount_cents"] for key, item in categories.items()}
        budget = build_budget_progress(budget, spent_by_category)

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
        "budget": budget,
        "small": {
            "limit_cents": limit_cents,
            "count": small_count,
            "amount_cents": small_amount_cents,
        },
    }
