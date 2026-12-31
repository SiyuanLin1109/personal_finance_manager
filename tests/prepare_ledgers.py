"""T24 从空库生成虚构样本。项目根目录执行 python -m tests.prepare_ledgers prepare。"""

import argparse
import filecmp
import shutil
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

from app import create_app
from budgets import save_budget
from db import get_db
from tests.start_sample import START_MONTHS, sample_path


PROJECT = Path(__file__).resolve().parents[1]
COPY = PROJECT / "instance" / "t24"

# 日期、方向、整数分、类别、渠道。未列出的场景只初始化预设或单独配置预算。
ENTRIES = {
    "income": [("2024-02-01", "income", 400000, "工资", "银行卡")],
    "leap": [
        ("2024-02-05", "expense", 800, "交通", "支付宝"),
        ("2024-02-05", "expense", 1200, "餐饮", "微信支付"),
        ("2024-02-08", "expense", 2000, "平台订阅", "银行卡"),
        ("2024-03-01", "expense", 100, "餐饮", "微信支付"),
    ],
    "year": [("2024-12-31", "expense", 10000, "餐饮", "微信支付")],
    "transfer": [("2024-03-31", "expense", 8000, "餐饮", "微信支付")],
    "fault-entry": [("2024-03-31", "expense", 1250, "餐饮", "微信支付")],
}

# 与整组保存接口一致，额度用元文本。
BUDGETS = {
    "year": [("2024-12", "3000", {"餐饮": "1200"})],
    "transfer": [
        ("2024-03", "100", {"餐饮": "80"}),
        ("2024-04", "100", {"交通": "80"}),
    ],
    "fault-budget": [("2024-03", "1000", {"餐饮": "800", "交通": "200"})],
    "performance": [("2024-02", "300000", {"餐饮": "50000"})],
}


def performance_entries():
    """固定 2,000 组，每组一笔收入和四笔支出，密集分布在同一闰月。"""
    expenses = ("服饰", "餐饮", "居住", "交通", "平台订阅", "其他")
    channels = ("微信支付", "支付宝", "银行卡")
    for i in range(2000):
        day = f"2024-02-{i % 29 + 1:02d}"
        yield day, "income", 15000, "兼职", "银行卡"
        for j, cents in enumerate((800, 1999, 2000, 6000)):
            category = expenses[(i + j) % len(expenses)]
            channel = channels[(i + j) % len(channels)]
            yield day, "expense", cents, category, channel


def seed(db: sqlite3.Connection, name: str) -> None:
    categories = {
        (row["direction"], row["name"]): row["id"]
        for row in db.execute("SELECT id, direction, name FROM categories")
    }
    channels = {row["name"]: row["id"] for row in db.execute("SELECT id, name FROM channels")}
    entries = performance_entries() if name == "performance" else ENTRIES.get(name, ())
    with db:
        db.executemany(
            """
            INSERT INTO entries(occurred_on, direction, amount_cents, category_id, channel_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                (day, direction, cents, categories[direction, category], channels[channel])
                for day, direction, cents, category, channel in entries
            ),
        )
    for month, total, items in BUDGETS.get(name, ()):
        save_budget(db, month, {
            "total_yuan": total,
            "categories": [
                {"category_id": categories["expense", key], "amount_yuan": value}
                for key, value in items.items()
            ],
        })


def prepare_sample(folder: Path, name: str, *, reset: bool = False) -> bool:
    """只在新库中写入。初始化、填充、检查并关闭后，再替换指定测试样本。"""
    path = sample_path(folder, name)
    if path.exists() and not reset:
        return False
    if any(Path(str(path) + suffix).exists() for suffix in ("-journal", "-wal", "-shm")):
        raise RuntimeError(f"发现 SQLite 事务文件，请停止服务并检查 {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as temp:
        staged = Path(temp) / path.name
        app = create_app({"DATABASE": staged, "TESTING": True})
        with app.app_context():
            db = get_db()
            seed(db, name)
            if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise RuntimeError(f"{name} 外键检查失败")
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError(f"{name} 完整性检查失败")
        staged.replace(path)
    return True


def copy_application(folder: Path) -> None:
    """仅同步应用源码、模板和离线资源，排除项目的 instance 目录。"""
    files = [
        "app.py", "db.py", "schema.sql", "ledger.py", "budgets.py", "reports.py", "validation.py",
        "orbit.py",
    ]
    sources = {folder / file: PROJECT / file for file in files}
    sources[folder / "start_sample.py"] = PROJECT / "tests" / "start_sample.py"
    for directory in ("templates", "static"):
        for source in (PROJECT / directory).rglob("*"):
            if source.is_file():
                sources[folder / source.relative_to(PROJECT)] = source
    for target, source in sources.items():
        if source.resolve() != source or target.resolve() != target:
            raise ValueError(f"拒绝通过链接同步 {source.name}")
        if target.exists():
            if target.stat().st_nlink != 1:
                raise ValueError(f"拒绝覆盖硬链接 {target}")
            if filecmp.cmp(source, target, shallow=False):
                continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)


def main():
    parser = argparse.ArgumentParser(description="准备 T24 测试与录屏账本")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("prepare", help="同步应用副本，仅补建缺少的样本")
    reset = commands.add_parser("reset", help="停止测试服务后，重建单个样本")
    reset.add_argument("name", choices=START_MONTHS)
    args = parser.parse_args()
    if args.action == "prepare":
        copy_application(COPY)
        for name in START_MONTHS:
            created = prepare_sample(COPY, name)
            print("新建" if created else "保留", sample_path(COPY, name))
    else:
        prepare_sample(COPY, args.name, reset=True)
        print("已复位", sample_path(COPY, args.name))


if __name__ == "__main__":
    main()
