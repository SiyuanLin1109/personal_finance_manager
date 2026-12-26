# 个人记账与消费分析系统

当前阶段为 [T09 完成收支表单和预设联动](docs/开发计划.md)。点击首页“记一笔”可以选择收支方向、填写四项信息并检查输入。**表单暂不写入账本**，首页仍显示空账本预览。后端已有收支保存与月明细接口，页面接入安排在 T13。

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

用近期版本的 Chrome 或 Edge 打开 [http://127.0.0.1:5000/](http://127.0.0.1:5000/)，无需登录。服务只监听本机回环地址，调试模式关闭。按 `Ctrl+C` 停止服务。

## T09 记账表单复核

按 [V01 关键状态](docs/账本首页与关键状态.md) 在 Chrome 或 Edge 中检查。每次打开表单时，页面从本机 `GET /api/bootstrap` 获取当天日期、类别和共用渠道。加载失败可点“重新加载”。

1. 先切到 2024 年 4 月，点“记一笔”。默认选中支出，发生日期仍是本机今天，类别和支付方式待选。
2. 填写金额 `1.234`、发生日期 `2024-03-31`，选择餐饮和微信支付。点“检查输入”，金额框应获得焦点，提示“金额最多保留两位小数”，保留原文和其余三项。改为 `12.50` 再检查，应显示“检查通过，尚未保存”。
3. 切换到收入。类别重置为“请选择”，可选工资等收入类别。原金额、日期和微信支付保留，渠道标签变为“收款方式”。改填 `4000.00`，选择工资和银行卡，按回车检查。
4. 分别在收入、支出中逐项留空，检查错误文字和焦点。再试明天的日期，应提示“发生日期不能晚于今天”。通过“取消”、右上角关闭按钮或 `Esc` 返回，首页月份不变。

表单检查只在浏览器执行。下方 T07 和 T08 的新增接口会实际写库。

## T07 选项接口

启动后可在浏览器打开 [GET /api/bootstrap](http://127.0.0.1:5000/api/bootstrap)，只读查看本机日期、按方向分组的类别、共用渠道和当前小额上限（分）。编号来自实际账本，不能假定与样例相同。

| 方法与路径 | JSON 请求体示例 | 成功结果 |
| --- | --- | --- |
| `POST /api/categories` | `{"direction":"expense","name":" 学习 "}` 或 `{"direction":"income","name":"稿费"}` | 201，返回编号、方向及去除首尾空白后的名称 |
| `POST /api/channels` | `{"name":"校园卡"}` | 201，返回编号及去除首尾空白后的名称 |

新增请求使用 `Content-Type: application/json`，成功后会写入当前账本。收入与支出分别查重，渠道全局查重，预设也参与。无效 JSON 返回 400，名称重复返回 409，字段无效返回 422。示例和错误格式见[接口约定](docs/接口约定.md)。

验证新增时建议运行 `python -m unittest discover -s tests -p "test_options.py" -v`。测试使用独立临时库，覆盖新增、查询、重名、重启和失败回滚，无需向正式账本写入测试选项。

## T08 收支与月度明细接口

两个接口均发送 `Content-Type: application/json`。新增会写入当前账本，试录请用下方的独立临时库测试。类别和渠道编号以 `GET /api/bootstrap` 返回值为准。

| 方法与路径 | JSON 请求体示例 | 成功结果 |
| --- | --- | --- |
| `POST /api/entries` | `{"direction":"expense","occurred_on":"2024-03-31","amount_yuan":"12.50","category_id":2,"channel_id":1}` | 201，`data` 包含新记录的 `id` 和 `affected_months: ["2024-03"]` |
| `POST /api/month-view` | `{"month":"2024-03"}` | 200，`data.month` 为所查年月，`data.entries` 为全部收支明细，空月返回空数组 |

收入使用 `income` 和收入类别，支出使用 `expense` 和支出类别，渠道共用。金额传正数元文本，示例中的 `"12.50"` 存为整数 1,250 分。补录按发生日期归月。明细按日期倒序，同日按编号倒序，包含方向、日期、金额分、类别和渠道的编号及名称。T08 只实现[整月视图](docs/接口约定.md)中的月份和明细。

在项目根目录激活 `finance` 后执行专项测试，无需启动服务。

```shell
python -m unittest discover -s tests -p "test_entries.py" -v
```

## 月份选择与离线检查

1. 首页默认显示本机当月。用年月两侧的箭头切换相邻月份，检查 12 月和次年 1 月能双向切换。
2. 点击年月打开选择面板。直接输入年份或用箭头调整年份，再点击月份确认。按 `Esc` 或点击面板外部可取消。“回到本月”和刷新页面都会回到本机当月。
3. 安装好 Python 依赖后可断开外网，保留本机 Flask 服务。打开浏览器开发者工具的“网络”面板，勾选“停用缓存”后刷新，确认资源都来自 `127.0.0.1:5000`，切月无需发送新请求。浏览器的“离线”模拟可能同时拦截本机服务。

模板在 `templates/index.html`，样式、月份脚本和图标在 `static/`。图表库使用 npm 发布包 `echarts@6.0.0` 中的 `dist/echarts.min.js`，与 [LICENSE](static/vendor/echarts/LICENSE)、[NOTICE](static/vendor/echarts/NOTICE) 和 [D3 许可](static/vendor/echarts/licenses/LICENSE-d3) 一并保存在 `static/vendor/echarts/`。运行项目无需 npm 或 CDN。T04 只加载本地库，绘图留到 T17。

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

## 运行自动化测试

在项目根目录激活 `finance` 后运行以下命令。测试使用独立数据库，覆盖 T03 初始化与回滚、T04 首页和本地资源、T06 共用校验、T07 选项接口、T08 收支保存和月度明细、T09 表单结构及错误提示关联，无需启动服务器。月份和表单的交互按上面的步骤在浏览器复核。

```shell
python -m unittest discover -s tests -v
```

单独验证 T06 时运行 `python -m unittest discover -s tests -p "test_validation.py" -v`。测试检查十进制元文本转整数分、真实日期、收支方向和类别及渠道编号，并通过 Flask 测试客户端核对字段错误。测试入口只在测试实例中注册。
