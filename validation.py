"""T06 共用字段校验。只读取引用，不写入账本或控制事务。"""

import re
import sqlite3
from datetime import date


SQLITE_MAX_INTEGER = 2**63 - 1


class ValidationError(ValueError):
    """field 使用请求中的字段路径，例如 categories[0].amount_yuan。"""

    def __init__(self, field: str | None, message: str):
        super().__init__(message)
        self.field = field
        self.message = message


def parse_amount_cents(value: object, field: str = "amount_yuan") -> int:
    """将收支、上限或预算的十进制元文本精确转换为正整数分。"""
    if value is None or value == "":
        raise ValidationError(field, "请输入金额")
    if not isinstance(value, str) or not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", value):
        raise ValidationError(field, "请用十进制数字填写金额")
    if value.startswith("-"):
        raise ValidationError(field, "金额必须大于零")

    yuan, _, fraction = value.partition(".")
    if len(fraction) > 2:
        raise ValidationError(field, "金额最多保留两位小数")

    # 先检查位数再转整数，超长输入也能得到字段错误。
    digits = (yuan + fraction.ljust(2, "0")).lstrip("0")
    if not digits:
        raise ValidationError(field, "金额必须大于零")
    maximum = str(SQLITE_MAX_INTEGER)
    if (len(digits), digits) > (len(maximum), maximum):
        raise ValidationError(field, "金额超出可保存范围")
    return int(digits)


def validate_occurred_on(value: object) -> str:
    """只接受 YYYY-MM-DD 格式、已到达的本机日历日期。"""
    if value is None or value == "":
        raise ValidationError("occurred_on", "请选择发生日期")
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValidationError("occurred_on", "请按 YYYY-MM-DD 填写发生日期")
    try:
        occurred_on = date.fromisoformat(value)
    except ValueError:
        raise ValidationError("occurred_on", "发生日期无效") from None
    if occurred_on > date.today():
        raise ValidationError("occurred_on", "发生日期不能晚于今天")
    return value


def validate_month(value: object) -> str:
    """所选年月允许是未来月份，只有收支日期受当天限制。"""
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", value):
        raise ValidationError("month", "请按 YYYY-MM 填写有效年月")
    if value.startswith("0000"):
        raise ValidationError("month", "年份不能为零")
    return value


def validate_direction(value: object) -> str:
    if not isinstance(value, str) or value not in ("income", "expense"):
        raise ValidationError("direction", "请选择收入或支出")
    return value


def validate_option_name(value: object) -> str:
    """类别和渠道共用名称规则，保留名称中间的空格。"""
    name = value.strip() if isinstance(value, str) else ""
    if not name:
        raise ValidationError("name", "请输入非空的选项名称")
    if "\x00" in name or re.search(r"[\ud800-\udfff]", name):
        raise ValidationError("name", "选项名称含有无效字符")
    return name


def validate_id(value: object, field: str) -> int:
    # JSON 布尔值在 Python 中是 int 的子类，不能将 true 当作编号 1。
    if type(value) is not int or not 1 <= value <= SQLITE_MAX_INTEGER:
        raise ValidationError(field, "编号必须是有效的正整数")
    return value


def validate_category_id(
    connection: sqlite3.Connection, value: object, direction: str, field: str = "category_id"
) -> int:
    if value is None or value == "":
        raise ValidationError(field, "请选择收入类别" if direction == "income" else "请选择消费类别")
    category_id = validate_id(value, field)
    row = connection.execute(
        "SELECT direction FROM categories WHERE id = ?", (category_id,)
    ).fetchone()
    if row is None:
        raise ValidationError(field, "所选类别不存在")
    if row[0] != direction:
        raise ValidationError(field, "所选类别与收支方向不匹配")
    return category_id


def validate_channel_id(connection: sqlite3.Connection, value: object) -> int:
    if value is None or value == "":
        raise ValidationError("channel_id", "请选择收付款方式")
    channel_id = validate_id(value, "channel_id")
    row = connection.execute(
        "SELECT 1 FROM channels WHERE id = ?", (channel_id,)
    ).fetchone()
    if row is None:
        raise ValidationError("channel_id", "所选收付款方式不存在")
    return channel_id


def validate_entry(connection: sqlite3.Connection, data: object) -> dict:
    """新增和编辑共用完整表单校验，返回已校验的字段，金额单位为分。"""
    if not isinstance(data, dict):
        raise ValidationError(None, "请提交完整的收支表单")
    direction = validate_direction(data.get("direction"))
    return {
        "direction": direction,
        "occurred_on": validate_occurred_on(data.get("occurred_on")),
        "amount_cents": parse_amount_cents(data.get("amount_yuan")),
        "category_id": validate_category_id(connection, data.get("category_id"), direction),
        "channel_id": validate_channel_id(connection, data.get("channel_id")),
    }
