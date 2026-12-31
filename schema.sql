-- 以新增表扩展旧账本，重复启动不覆盖已有记录。
PRAGMA foreign_keys = ON;
BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY,
    direction TEXT NOT NULL CHECK (direction IN ('income', 'expense')),
    name TEXT NOT NULL CHECK (length(trim(name)) > 0 AND name = trim(name)),
    UNIQUE (direction, name),
    UNIQUE (id, direction)
);

CREATE TABLE IF NOT EXISTS channels (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0 AND name = trim(name))
);

CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    direction TEXT NOT NULL CHECK (direction IN ('income', 'expense')),
    occurred_on TEXT NOT NULL
        CHECK (occurred_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    amount_cents INTEGER NOT NULL
        CHECK (typeof(amount_cents) = 'integer' AND amount_cents > 0),
    category_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL REFERENCES channels(id),
    FOREIGN KEY (category_id, direction) REFERENCES categories(id, direction)
);

CREATE INDEX IF NOT EXISTS idx_entries_date_id
    ON entries(occurred_on DESC, id DESC);

CREATE TABLE IF NOT EXISTS monthly_budgets (
    month TEXT NOT NULL PRIMARY KEY
        CHECK (month GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]'
               AND substr(month, 6, 2) BETWEEN '01' AND '12'),
    total_cents INTEGER NOT NULL
        CHECK (typeof(total_cents) = 'integer' AND total_cents > 0)
);

CREATE TABLE IF NOT EXISTS category_budgets (
    month TEXT NOT NULL REFERENCES monthly_budgets(month),
    category_id INTEGER NOT NULL,
    direction TEXT NOT NULL DEFAULT 'expense' CHECK (direction = 'expense'),
    amount_cents INTEGER NOT NULL
        CHECK (typeof(amount_cents) = 'integer' AND amount_cents > 0),
    PRIMARY KEY (month, category_id),
    FOREIGN KEY (category_id, direction) REFERENCES categories(id, direction)
);

CREATE TABLE IF NOT EXISTS settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    limit_cents INTEGER NOT NULL
        CHECK (typeof(limit_cents) = 'integer' AND limit_cents > 0)
);

CREATE TABLE IF NOT EXISTS account_details (
    channel_id INTEGER PRIMARY KEY REFERENCES channels(id),
    opening_cents INTEGER NOT NULL,
    suffix TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS entry_titles (
    entry_id INTEGER PRIMARY KEY REFERENCES entries(id) ON DELETE CASCADE,
    title TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transfers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_on TEXT NOT NULL,
    source_id INTEGER NOT NULL REFERENCES channels(id),
    destination_id INTEGER NOT NULL REFERENCES channels(id),
    amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
    CHECK(source_id <> destination_id)
);

CREATE TABLE IF NOT EXISTS goals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    target_cents INTEGER NOT NULL CHECK(target_cents > 0),
    deadline TEXT NOT NULL,
    icon TEXT NOT NULL
);

-- 存入是对已有资金的标记，不是新的支出。
CREATE TABLE IF NOT EXISTS deposits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    goal_id INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
    channel_id INTEGER NOT NULL REFERENCES channels(id),
    amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
    occurred_on TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bills (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
    day INTEGER NOT NULL CHECK(day BETWEEN 1 AND 31),
    start_month TEXT NOT NULL,
    channel_id INTEGER NOT NULL REFERENCES channels(id),
    category_id INTEGER NOT NULL REFERENCES categories(id)
);

CREATE TABLE IF NOT EXISTS bill_payments (
    bill_id INTEGER NOT NULL REFERENCES bills(id) ON DELETE CASCADE,
    month TEXT NOT NULL,
    entry_id INTEGER UNIQUE NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
    PRIMARY KEY(bill_id, month)
);

CREATE TABLE IF NOT EXISTS preferences (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    nickname TEXT NOT NULL DEFAULT '我',
    theme TEXT NOT NULL DEFAULT 'light',
    channel_id INTEGER REFERENCES channels(id),
    direction TEXT NOT NULL DEFAULT 'expense',
    hide_amounts INTEGER NOT NULL DEFAULT 0,
    budget_alert INTEGER NOT NULL DEFAULT 1,
    bill_alert INTEGER NOT NULL DEFAULT 1,
    daily_alert INTEGER NOT NULL DEFAULT 0,
    weekly_alert INTEGER NOT NULL DEFAULT 0
);
INSERT OR IGNORE INTO preferences(id) VALUES (1);

INSERT INTO categories(direction, name) VALUES
    ('expense', '服饰'), ('expense', '餐饮'), ('expense', '居住'),
    ('expense', '交通'), ('expense', '平台订阅'), ('expense', '其他'),
    ('income', '工资'), ('income', '生活费'), ('income', '兼职'),
    ('income', '奖金'), ('income', '其他')
ON CONFLICT(direction, name) DO NOTHING;

INSERT INTO channels(name) VALUES ('微信支付'), ('支付宝'), ('银行卡')
ON CONFLICT(name) DO NOTHING;

INSERT INTO settings(id, limit_cents) VALUES (1, 2000)
ON CONFLICT(id) DO NOTHING;
COMMIT;
