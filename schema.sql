-- 仅初始化同版本账本。后续表结构变更需要单独迁移。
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
