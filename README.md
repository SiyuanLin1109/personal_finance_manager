# 个人记账与消费分析系统

当前阶段为 [T06 统一金额、日期及引用校验](docs/开发计划.md)。后端共用校验见 [validation.py](validation.py)。首页沿用 [V01 设计稿](docs/账本首页与关键状态.md) 和 T04 的空账本预览，切月不查询收支或写入预算，记账和设置按钮暂时禁用。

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

在项目根目录激活 `finance` 后运行以下命令。测试使用独立数据库，覆盖 T03 初始化与回滚、T04 首页和本地资源、T06 共用校验，无需启动服务器。月份面板的点击和键盘操作按上面的步骤在浏览器复核。

```shell
python -m unittest discover -s tests -v
```

单独验证 T06 时运行 `python -m unittest discover -s tests -p "test_validation.py" -v`。测试检查十进制元文本转整数分、真实日期、收支方向和类别及渠道编号，并通过 Flask 测试客户端核对字段错误。测试入口只在测试实例中注册。
