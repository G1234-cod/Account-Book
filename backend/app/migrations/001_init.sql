-- ============================================================
-- 个人无感自动记账系统 PRD v3.0 初始 schema
-- SQLite 3；日期时间均为带 +08:00 偏移的 ISO 8601 文本
-- ============================================================

CREATE TABLE IF NOT EXISTS schema_migrations (
    version     INTEGER PRIMARY KEY,
    applied_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS categories (
    code        TEXT PRIMARY KEY CHECK (length(code) BETWEEN 2 AND 32),
    name        TEXT NOT NULL UNIQUE,
    cost_type   TEXT NOT NULL CHECK (cost_type IN ('rigid', 'elastic', 'invest')),
    sort_order  INTEGER NOT NULL DEFAULT 100,
    is_active   INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    is_system   INTEGER NOT NULL DEFAULT 0 CHECK (is_system IN (0, 1)),
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

-- 周期账单规则（必须先于 bills 建表）
CREATE TABLE IF NOT EXISTS recurring_rules (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL,
    amount_cents    INTEGER NOT NULL CHECK (amount_cents > 0),
    direction       TEXT NOT NULL DEFAULT 'out' CHECK (direction IN ('out', 'in')),
    tx_type         TEXT NOT NULL DEFAULT 'expense'
                    CHECK (tx_type IN ('expense', 'split_in', 'refund', 'transfer', 'lend', 'repay', 'income')),
    category_code   TEXT NOT NULL REFERENCES categories(code),
    sub_tag         TEXT NOT NULL DEFAULT '' CHECK (sub_tag IN ('', 'breakfast', 'lunch', 'dinner')),
    day_of_month    INTEGER NOT NULL CHECK (day_of_month BETWEEN -1 AND 31 AND day_of_month <> 0),
    next_run_at     TEXT NOT NULL,          -- 到期日 04:05:00+08:00
    last_run_at     TEXT DEFAULT NULL,
    last_run_status TEXT DEFAULT NULL
                    CHECK (last_run_status IS NULL OR last_run_status IN ('booked', 'skipped_duplicate', 'skipped_missed')),
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    note            TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL,
    CHECK (
        (tx_type IN ('expense', 'lend') AND direction = 'out')
        OR (tx_type IN ('split_in', 'refund', 'income', 'repay') AND direction = 'in')
        OR (tx_type = 'transfer')
    )
);

CREATE TABLE IF NOT EXISTS bills (
    id                        INTEGER PRIMARY KEY AUTOINCREMENT,
    channel                   TEXT NOT NULL
                              CHECK (channel IN ('wechat', 'alipay', 'bank_sms', 'manual', 'recurring', 'csv', 'other')),
    source_type               TEXT NOT NULL
                              CHECK (source_type IN ('sync', 'recurring', 'csv_diff', 'manual')),
    direction                 TEXT NOT NULL CHECK (direction IN ('out', 'in')),
    tx_type                   TEXT NOT NULL
                              CHECK (tx_type IN ('expense', 'split_in', 'refund', 'transfer', 'lend', 'repay', 'income')),
    amount_cents              INTEGER NOT NULL CHECK (amount_cents > 0),
    currency                  TEXT NOT NULL DEFAULT 'CNY' CHECK (currency = 'CNY'),
    raw_payee                 TEXT NOT NULL DEFAULT '',
    raw_text                  TEXT NOT NULL DEFAULT '',
    category_code             TEXT NOT NULL REFERENCES categories(code),
    sub_tag                   TEXT NOT NULL DEFAULT '' CHECK (sub_tag IN ('', 'breakfast', 'lunch', 'dinner')),
    biz_date                  TEXT NOT NULL CHECK (biz_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    pay_time                  TEXT NOT NULL,                -- ISO 8601 +08:00
    account_from              TEXT DEFAULT NULL,
    account_to                TEXT DEFAULT NULL,
    note                      TEXT NOT NULL DEFAULT '',
    related_bill_id           INTEGER REFERENCES bills(id),
    suggested_related_bill_id INTEGER REFERENCES bills(id),
    possible_duplicate_of     INTEGER REFERENCES bills(id),
    rule_source               TEXT NOT NULL
                              CHECK (rule_source IN ('keyword', 'payee_map', 'time_guess', 'default', 'manual', 'recurring', 'import')),
    is_low_confidence         INTEGER NOT NULL DEFAULT 0 CHECK (is_low_confidence IN (0, 1)),
    is_manual_locked          INTEGER NOT NULL DEFAULT 0 CHECK (is_manual_locked IN (0, 1)),
    reviewed_at               TEXT DEFAULT NULL,
    source_bill_id            TEXT DEFAULT NULL,           -- AutoAccounting 账单 id
    external_txn_id           TEXT DEFAULT NULL,           -- 微信/支付宝/银行交易单号
    source_ref                TEXT DEFAULT NULL,           -- CSV 补录幂等键
    recurring_rule_id         INTEGER REFERENCES recurring_rules(id) ON DELETE SET NULL,
    deleted_at                TEXT DEFAULT NULL,
    created_at                TEXT NOT NULL,
    updated_at                TEXT NOT NULL,
    CHECK (
        (tx_type IN ('expense', 'lend') AND direction = 'out')
        OR (tx_type IN ('split_in', 'refund', 'income', 'repay') AND direction = 'in')
        OR (tx_type = 'transfer')
    ),
    CHECK (related_bill_id IS NULL OR related_bill_id <> id),
    CHECK (suggested_related_bill_id IS NULL OR suggested_related_bill_id <> id),
    CHECK (possible_duplicate_of IS NULL OR possible_duplicate_of <> id)
);

CREATE INDEX IF NOT EXISTS idx_bills_biz_date ON bills(biz_date);
CREATE INDEX IF NOT EXISTS idx_bills_fold ON bills(biz_date, category_code, sub_tag) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_bills_month_tx ON bills(biz_date, tx_type) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_bills_review ON bills(rule_source, is_low_confidence, reviewed_at) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_bills_channel_date ON bills(channel, biz_date) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_bills_related ON bills(related_bill_id);
CREATE INDEX IF NOT EXISTS idx_bills_suggested ON bills(suggested_related_bill_id);
CREATE INDEX IF NOT EXISTS idx_bills_recurring ON bills(recurring_rule_id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_bills_source_bill ON bills(channel, source_bill_id) WHERE source_bill_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS ux_bills_external_txn ON bills(external_txn_id) WHERE external_txn_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS ux_bills_source_ref ON bills(source_ref) WHERE source_ref IS NOT NULL;

CREATE TABLE IF NOT EXISTS bill_events (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    bill_id      INTEGER NOT NULL REFERENCES bills(id),
    event_type   TEXT NOT NULL CHECK (event_type IN (
                    'sync_insert', 'sync_update', 'manual_create', 'manual_patch',
                    'review_update', 'reclassify', 'csv_import', 'delete', 'restore'
                 )),
    actor        TEXT NOT NULL CHECK (actor IN ('system', 'user', 'scheduler')),
    before_json  TEXT DEFAULT NULL,
    after_json   TEXT DEFAULT NULL,
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bill_events_bill ON bill_events(bill_id, created_at);

CREATE TABLE IF NOT EXISTS budgets (
    month                      TEXT PRIMARY KEY CHECK (month GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]'),
    total_elastic_limit_cents  INTEGER NOT NULL DEFAULT 0 CHECK (total_elastic_limit_cents >= 0),
    observation_mode           INTEGER NOT NULL DEFAULT 0 CHECK (observation_mode IN (0, 1)),
    created_at                 TEXT NOT NULL,
    updated_at                 TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS payee_mappings (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    channel           TEXT NOT NULL DEFAULT ''
                      CHECK (channel IN ('', 'wechat', 'alipay', 'bank_sms', 'manual', 'recurring', 'csv', 'other')),
    raw_payee         TEXT NOT NULL CHECK (length(trim(raw_payee)) > 0),
    alias             TEXT NOT NULL DEFAULT '',
    default_tx_type   TEXT NOT NULL DEFAULT 'expense'
                      CHECK (default_tx_type IN ('expense', 'split_in', 'refund', 'transfer', 'lend', 'repay', 'income')),
    default_category  TEXT NOT NULL REFERENCES categories(code),
    sub_tag           TEXT NOT NULL DEFAULT '' CHECK (sub_tag IN ('', 'breakfast', 'lunch', 'dinner')),
    priority          INTEGER NOT NULL DEFAULT 100,
    is_active         INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    UNIQUE (channel, raw_payee)
);
CREATE INDEX IF NOT EXISTS idx_payee_mappings_lookup ON payee_mappings(raw_payee, is_active, priority);

CREATE TABLE IF NOT EXISTS sync_runs (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    trigger_type       TEXT NOT NULL CHECK (trigger_type IN ('scheduled', 'manual', 'upload')),
    status             TEXT NOT NULL CHECK (status IN ('success', 'partial', 'failed')),
    backup_filename    TEXT DEFAULT NULL,
    backup_sha256      TEXT DEFAULT NULL,
    total_rows         INTEGER NOT NULL DEFAULT 0,
    inserted           INTEGER NOT NULL DEFAULT 0,
    updated            INTEGER NOT NULL DEFAULT 0,
    skipped            INTEGER NOT NULL DEFAULT 0,
    skipped_non_cny    INTEGER NOT NULL DEFAULT 0,
    skipped_other_book INTEGER NOT NULL DEFAULT 0,
    skipped_invalid    INTEGER NOT NULL DEFAULT 0,
    error_message      TEXT DEFAULT NULL,
    started_at         TEXT NOT NULL,
    finished_at        TEXT DEFAULT NULL
);
CREATE INDEX IF NOT EXISTS idx_sync_runs_started ON sync_runs(started_at);

CREATE TABLE IF NOT EXISTS sync_state (
    id                     INTEGER PRIMARY KEY CHECK (id = 1),
    last_success_at        TEXT DEFAULT NULL,
    last_attempt_at        TEXT DEFAULT NULL,
    last_status            TEXT DEFAULT NULL CHECK (last_status IS NULL OR last_status IN ('success', 'partial', 'failed')),
    last_error             TEXT DEFAULT NULL,
    consecutive_failures   INTEGER NOT NULL DEFAULT 0,
    last_backup_filename   TEXT DEFAULT NULL,
    last_backup_at         TEXT DEFAULT NULL,   -- 由备份文件名时间戳解析出的备份包生成时间
    last_backup_sha256     TEXT DEFAULT NULL,
    updated_at             TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reconcile_runs (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    channel              TEXT NOT NULL CHECK (channel IN ('wechat', 'alipay', 'csv', 'other')),
    filename             TEXT NOT NULL,
    file_sha256          TEXT NOT NULL,
    date_from            TEXT NOT NULL,
    date_to              TEXT NOT NULL,
    csv_rows             INTEGER NOT NULL,
    ignored_rows         INTEGER NOT NULL DEFAULT 0,
    db_rows              INTEGER NOT NULL,
    matched_rows         INTEGER NOT NULL,
    missing_count        INTEGER NOT NULL,
    extra_count          INTEGER NOT NULL,
    missing_payload_json TEXT NOT NULL,   -- JSON 数组：可补录的疑似漏记行
    created_at           TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reconcile_runs_created ON reconcile_runs(created_at);

INSERT OR IGNORE INTO schema_migrations(version, applied_at)
VALUES (1, '2026-12-27T00:00:00+08:00');

INSERT OR IGNORE INTO categories (code, name, cost_type, sort_order, is_active, is_system, created_at, updated_at) VALUES
('meal',      '正餐饮食',     'rigid',   10, 1, 1, '2026-12-27T00:00:00+08:00', '2026-12-27T00:00:00+08:00'),
('housing',   '居住固定',     'rigid',   20, 1, 1, '2026-12-27T00:00:00+08:00', '2026-12-27T00:00:00+08:00'),
('transport', '交通出行',     'rigid',   30, 1, 1, '2026-12-27T00:00:00+08:00', '2026-12-27T00:00:00+08:00'),
('medical',   '医疗健康',     'rigid',   40, 1, 1, '2026-12-27T00:00:00+08:00', '2026-12-27T00:00:00+08:00'),
('ai_infra',  'AI 与技术设施', 'invest',  50, 1, 1, '2026-12-27T00:00:00+08:00', '2026-12-27T00:00:00+08:00'),
('snack',     '零食饮品',     'elastic', 60, 1, 1, '2026-12-27T00:00:00+08:00', '2026-12-27T00:00:00+08:00'),
('shopping',  '日用购物',     'elastic', 70, 1, 1, '2026-12-27T00:00:00+08:00', '2026-12-27T00:00:00+08:00'),
('social',    '娱乐社交',     'elastic', 80, 1, 1, '2026-12-27T00:00:00+08:00', '2026-12-27T00:00:00+08:00'),
('learning',  '学习考试',     'elastic', 90, 1, 1, '2026-12-27T00:00:00+08:00', '2026-12-27T00:00:00+08:00'),
('other',     '其他/待归类',  'elastic', 99, 1, 1, '2026-12-27T00:00:00+08:00', '2026-12-27T00:00:00+08:00');

INSERT OR IGNORE INTO sync_state (id, updated_at)
VALUES (1, '2026-12-27T00:00:00+08:00');

INSERT OR IGNORE INTO settings (key, value, updated_at) VALUES
('source_book_name',       '默认账本', '2026-12-27T00:00:00+08:00'),
('sync_time',              '04:10',    '2026-12-27T00:00:00+08:00'),
('alert_threshold_hours',  '40',       '2026-12-27T00:00:00+08:00'),
('backup_stale_threshold_hours', '168', '2026-12-27T00:00:00+08:00'),
('raw_text_keep_days',     '90',       '2026-12-27T00:00:00+08:00'),
('dedup_window_seconds',   '10',       '2026-12-27T00:00:00+08:00'),
('aa_link_window_hours',   '48',       '2026-12-27T00:00:00+08:00');
