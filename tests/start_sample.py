"""T24 测试副本入口。只打开已生成的指定样本。"""

import argparse
from datetime import date
from pathlib import Path


# 固定样例只指定首页展示月。日期校验和记账表单仍使用本机当天。
START_MONTHS = {
    "empty": None,
    "income": "2024-02",
    "leap": "2024-02",
    "year": "2024-12",
    "transfer": "2024-03",
    "performance": "2024-02",
    "fault-entry": "2024-03",
    "fault-budget": "2024-03",
    "rehearsal": None,
    "recording": None,
}


def sample_path(folder: Path, name: str) -> Path:
    if name not in START_MONTHS:
        raise ValueError("未知的账本名称")
    path = folder / "instance" / f"{name}.sqlite3"
    if path.resolve() != path or (path.exists() and path.stat().st_nlink != 1):
        raise ValueError(f"拒绝使用链接指向的账本 {path}")
    return path


def main():
    parser = argparse.ArgumentParser(description="启动 T24 独立测试副本")
    parser.add_argument("name", choices=START_MONTHS)
    name = parser.parse_args().name
    folder = Path(__file__).resolve().parent
    if folder.name != "t24" or folder.parent.name != "instance":
        parser.error("请先准备副本，再运行 python instance/t24/start_sample.py 账本名")
    path = sample_path(folder, name)
    if not path.is_file():
        parser.error(f"缺少样本 {path}，请重新执行 prepare")

    from app import create_app
    from flask import render_template

    app = create_app({"DATABASE": path})
    month = START_MONTHS[name]
    if month:
        # 若先打开本机当月，预算沿用会提前填入跨年用例的次年 1 月。
        first = date.fromisoformat(month + "-01")
        app.view_functions["index"] = lambda: render_template("index.html", today=first)

    print(f"测试账本 {path}，首页 {month or '本机当月'}", flush=True)
    app.run(host="127.0.0.1", port=5000, debug=False)


if __name__ == "__main__":
    main()
