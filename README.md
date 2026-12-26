# 个人记账与消费分析系统

当前阶段为 [T02 初始化本机服务与账本](docs/开发计划.md)。首页仅显示启动状态，无需注册或登录。建表、索引和预设数据留到 T03，当前还不能录入账目。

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

首次启动时，`db.py` 在项目根目录下自动创建 **`instance/ledger.sqlite3`**。路径以 `db.py` 的位置为准，切换终端工作目录后启动仍会打开同一文件。T02 不写入表或数据，所以新文件可能显示为 0 字节。

`instance/` 已由 Git 忽略。备份时先停止服务，再复制账本文件。移走或改名后，应用会在原位置创建新空库。

## 检查启动结果

在服务运行时，另开一个终端进入项目根目录，执行以下命令。

```shell
netstat -ano -p tcp | findstr ":5000"
dir instance
```

检查监听行的本地地址为 `127.0.0.1:5000`。停止服务后重新运行 `python app.py`，确认首页仍可直接打开，账本文件的创建时间不变。需要验证首次创建时，请在独立目录中复制 `app.py` 和 `db.py` 运行，保留原账本。
