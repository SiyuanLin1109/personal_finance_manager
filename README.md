# 个人记账与消费分析系统

当前阶段为 [T03 建立表、索引与预设数据](docs/开发计划.md)。启动时自动初始化 SQLite 账本。首页仅显示启动状态，无需登录，暂未提供记账或设置界面。

## 使用已有的 Conda 环境

在 Windows 的 Anaconda Prompt 中进入项目根目录，激活已有的 `finance` 环境。

```shell
conda activate finance
python --version
python -m pip show Flask
```

本机已验证 Python 3.11.18 和 Flask 3.1.3。SQLite 由 Python 标准库 `sqlite3` 提供。若 Flask 缺失或版本不符，执行 `python -m pip install -r requirements.txt`。

## 启动与停止

```shell
python app.py
```

打开 [http://127.0.0.1:5000/](http://127.0.0.1:5000/)，应看到“本机服务已启动，账本已就绪。”服务只监听本机回环地址，调试模式关闭。按 `Ctrl+C` 停止服务。

## 账本位置

首次启动时，`db.py` 在项目根目录下自动创建 **`instance/ledger.sqlite3`**。如果已有 T02 的空账本，直接启动即可。账本和 [schema.sql](schema.sql) 的路径均以 `db.py` 的位置为准，从其他目录启动仍会打开同一文件。

每次启动在同一事务中执行建表、建索引和预设写入。重复启动保留已有记录和设置，失败时回滚本次初始化。脚本用于相同版本的账本，已有表的结构变更需要单独迁移。

| 初始化内容 | 首次启动结果 |
| --- | --- |
| 业务表 | `categories`、`channels`、`entries`、`monthly_budgets`、`category_budgets`、`settings` |
| 明细索引 | `idx_entries_date_id`，按发生日期倒序，同日按编号倒序 |
| 支出类别 | 服饰、餐饮、居住、交通、平台订阅、其他 |
| 收入类别 | 工资、生活费、兼职、奖金、其他 |
| 共用渠道 | 微信支付、支付宝、银行卡 |
| 全局小额上限 | 2,000 分（20.00 元） |

表关系与字段约束见[数据库设计](docs/数据库设计.md)。`instance/` 已由 Git 忽略。备份时先停止服务，再复制账本文件。移走或改名后，应用会在原位置创建仅含预设的新账本。

## 检查启动结果

在服务运行时，另开一个终端进入项目根目录，执行以下命令。

```shell
netstat -ano -p tcp | findstr ":5000"
dir instance
```

检查监听行的本地地址为 `127.0.0.1:5000`。停止服务后重新运行 `python app.py`，确认首页仍可直接打开，账本文件的创建时间不变。

## 运行 T03 测试

在项目根目录激活 `finance` 后运行以下命令。测试使用独立临时库，覆盖预设、索引、约束、重启保留数据和初始化失败回滚，无需启动服务器。

```shell
python -m unittest discover -s tests -v
```
