-- Initial database schema definition for SATIM Payment Anomaly Intelligence
-- Business entity tables and indexes will be defined here in upcoming phases.-- =====================================================================
-- SATIM Payment Anomaly Intelligence - SQLite schema (matches Build Spec v2)
-- The whole database is rebuilt by `make pipeline`. Raw CSVs stay in data/raw.
-- Rules: the card column is never stored, dates are ISO text (YYYY-MM-DD),
-- JSON columns hold computed evidence, every value is written by the pipeline.
-- Run these pragmas on EVERY connection (foreign keys are off by default in SQLite).
-- =====================================================================
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

-- ---------------------------------------------------------------------
-- 1. Pipeline + config + quality
-- ---------------------------------------------------------------------
CREATE TABLE pipeline_runs (
    run_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at   TEXT NOT NULL,
    finished_at  TEXT,
    git_commit   TEXT,
    data_as_of   TEXT,                         -- last date in the data = "today" for the UI
    threshold    REAL,
    params_json  TEXT CHECK (params_json IS NULL OR json_valid(params_json))
);

-- Thresholds, level bands, cost assumptions, playbook (who acts / first actions),
-- type rules. Editing a row here must change the product (B1-B3 traceability).
CREATE TABLE config (
    key         TEXT PRIMARY KEY,              -- e.g. 'threshold', 'level_bands', 'costs', 'playbook'
    value       TEXT NOT NULL CHECK (json_valid(value)),
    description TEXT
);

-- Data quality cards on the Evaluation page (M1: documented cleaning rules)
CREATE TABLE cleaning_log (
    rule_id       TEXT PRIMARY KEY,            -- 'CLN-01'...
    description   TEXT NOT NULL,
    action        TEXT NOT NULL,               -- drop / keep / exclude_from_sums / normalise
    rows_affected INTEGER NOT NULL DEFAULT 0
);

-- Metrics, PR curve, rejected alternative, blind spots, backtest, validation splits
CREATE TABLE eval_results (
    name         TEXT PRIMARY KEY,             -- 'metrics','pr_curve','alternative','blind_spots','backtest'
    payload_json TEXT NOT NULL CHECK (json_valid(payload_json)),
    created_at   TEXT NOT NULL
);

CREATE TABLE calendar (
    date         TEXT PRIMARY KEY,
    weekday      INTEGER NOT NULL,             -- 0 = Monday
    day_type     TEXT NOT NULL CHECK (day_type IN ('working','friday','saturday','holiday')),
    is_weekend   INTEGER NOT NULL,
    is_holiday   INTEGER NOT NULL DEFAULT 0,
    holiday_name TEXT,
    source       TEXT                          -- public calendar citation
);

-- ---------------------------------------------------------------------
-- 2. Cleaned data (no card column anywhere)
-- ---------------------------------------------------------------------
CREATE TABLE merchants (
    merchant_id  TEXT PRIMARY KEY,
    category     TEXT NOT NULL,
    first_seen   TEXT NOT NULL,
    last_seen    TEXT NOT NULL,
    active_days  INTEGER NOT NULL DEFAULT 0,
    in_train     INTEGER NOT NULL,
    is_new       INTEGER NOT NULL DEFAULT 0,   -- under 14 active days (cold start)
    health_score REAL,                         -- latest value from merchant_health_daily
    health_band  TEXT CHECK (health_band IN ('green','amber','red'))
);

CREATE TABLE transactions_clean (
    tx_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    merchant_id TEXT NOT NULL REFERENCES merchants(merchant_id),
    ts          TEXT NOT NULL,
    date        TEXT NOT NULL,
    hour        INTEGER,                       -- NULL when the source has no time part
    amount      REAL,                          -- NULL when missing
    channel     TEXT NOT NULL,
    status_group TEXT NOT NULL CHECK (status_group IN ('success','rejected','cancelled','other')),
    status_raw  TEXT NOT NULL,
    category    TEXT NOT NULL,
    is_refund   INTEGER NOT NULL DEFAULT 0,    -- negative amounts
    split       TEXT NOT NULL CHECK (split IN ('train','test'))
);
CREATE INDEX ix_tx_merchant_date ON transactions_clean (merchant_id, date);
CREATE INDEX ix_tx_date          ON transactions_clean (date);
CREATE INDEX ix_tx_channel_date  ON transactions_clean (channel, date);
CREATE INDEX ix_tx_status_date   ON transactions_clean (status_group, date);

-- ---------------------------------------------------------------------
-- 3. Aggregates. merchant_day is a COMPLETE GRID (merchant x date, zero-filled)
--    so interruption days exist and every y_pred_template pair has a row.
-- ---------------------------------------------------------------------
CREATE TABLE merchant_day (
    merchant_id          TEXT NOT NULL REFERENCES merchants(merchant_id),
    date                 TEXT NOT NULL,
    split                TEXT NOT NULL CHECK (split IN ('train','test')),
    day_type             TEXT NOT NULL,
    txn_count            INTEGER NOT NULL,
    success_count        INTEGER NOT NULL,
    rejected_count       INTEGER NOT NULL,
    cancelled_count      INTEGER NOT NULL,
    rejection_rate       REAL,
    total_amount         REAL NOT NULL,
    success_amount       REAL NOT NULL,
    mean_amount          REAL,
    n_channels           INTEGER,
    zero_day             INTEGER NOT NULL,
    silent_gap_hours     REAL,                 -- only when timestamps have a time part
    weekday              INTEGER NOT NULL,
    is_weekend           INTEGER NOT NULL,
    is_holiday           INTEGER NOT NULL,
    days_since_first_seen INTEGER NOT NULL,
    PRIMARY KEY (merchant_id, date)
);
CREATE INDEX ix_md_date ON merchant_day (date);

CREATE TABLE merchant_channel_day (
    merchant_id    TEXT NOT NULL REFERENCES merchants(merchant_id),
    date           TEXT NOT NULL,
    channel        TEXT NOT NULL,
    txn_count      INTEGER NOT NULL,
    rejected_count INTEGER NOT NULL,
    amount         REAL NOT NULL,
    PRIMARY KEY (merchant_id, date, channel)
);

-- Optional: filled only if the data has a time part (hourly trends, interruption signal)
CREATE TABLE merchant_hour (
    merchant_id    TEXT NOT NULL REFERENCES merchants(merchant_id),
    date           TEXT NOT NULL,
    hour           INTEGER NOT NULL,
    txn_count      INTEGER NOT NULL,
    rejected_count INTEGER NOT NULL,
    amount         REAL NOT NULL,
    PRIMARY KEY (merchant_id, date, hour)
);

CREATE TABLE network_day (
    date              TEXT PRIMARY KEY,
    txn_count         INTEGER NOT NULL,
    amount            REAL NOT NULL,
    rejection_rate    REAL,
    merchants_active  INTEGER NOT NULL,
    expected_count    REAL,                    -- for "transactions vs usual"
    expected_amount   REAL
);

-- ---------------------------------------------------------------------
-- 4. Detection output. One row per merchant-day: reference band + scores.
--    Feeds: trend bands, actual-vs-expected charts, heatmap, replay,
--    and y_pred_anomalies.csv (split = 'test').
-- ---------------------------------------------------------------------
CREATE TABLE merchant_day_scores (
    merchant_id         TEXT NOT NULL REFERENCES merchants(merchant_id),
    date                TEXT NOT NULL,
    split               TEXT NOT NULL CHECK (split IN ('train','test')),
    score_source        TEXT NOT NULL CHECK (score_source IN ('out_of_fold','test')),
    baseline_source     TEXT NOT NULL CHECK (baseline_source IN ('own_history','peers','network')),
    baseline_confidence TEXT NOT NULL CHECK (baseline_confidence IN ('high','medium','low')),
    baseline_window_start TEXT,                -- evidence drawer: baseline window used
    baseline_window_end   TEXT,
    expected_count      REAL,
    lower_count         REAL,
    upper_count         REAL,
    expected_amount     REAL,
    expected_rej_rate   REAL,
    ratio_count         REAL,
    ratio_amount        REAL,
    z_count             REAL,
    z_amount            REAL,
    z_rej               REAL,
    rej_delta           REAL,
    rule_score          REAL NOT NULL,
    model_prob          REAL,
    anomaly_score       REAL NOT NULL,         -- 0.5 * model + 0.5 * rule, continuous 0-1
    is_anomaly          INTEGER NOT NULL,      -- score above threshold
    features_json       TEXT CHECK (features_json IS NULL OR json_valid(features_json)),
    PRIMARY KEY (merchant_id, date)
);
CREATE INDEX ix_mds_date ON merchant_day_scores (date);

-- Incidents come first because anomalies reference them.
CREATE TABLE incidents (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    start_date       TEXT NOT NULL,
    end_date         TEXT NOT NULL,
    type             TEXT NOT NULL,            -- dominant anomaly type
    scope            TEXT NOT NULL CHECK (scope IN ('single','channel_wide','category_wide')),
    shared_factor    TEXT,                     -- channel or category name when systemic
    merchants_json   TEXT NOT NULL CHECK (json_valid(merchants_json)),
    merchant_count   INTEGER NOT NULL,
    level            TEXT NOT NULL CHECK (level IN ('Critical','High','Medium','Low')),
    impact_dzd       REAL NOT NULL DEFAULT 0,
    -- priority components (static). Urgency and rank depend on the "as of" date,
    -- so the API recomputes them for /incidents?date= and /replay.
    impact_pct       REAL,                     -- percentile of impact_dzd
    confidence_score REAL,
    actionability    REAL,
    priority_score   REAL,                     -- as of pipeline_runs.data_as_of
    rank             INTEGER,                  -- as of pipeline_runs.data_as_of
    who_acts         TEXT,
    first_actions_json TEXT CHECK (first_actions_json IS NULL OR json_valid(first_actions_json)),
    auto_status      TEXT NOT NULL DEFAULT 'Active'
                     CHECK (auto_status IN ('Active','Recovering','Resolved')),   -- from data rules
    status           TEXT NOT NULL DEFAULT 'Active'
                     CHECK (status IN ('Active','Acknowledged','Recovering','Resolved','Dismissed')), -- effective (with operator overlay)
    recovered_on     TEXT                      -- used by similar cases ("how it ended")
);
CREATE INDEX ix_inc_dates  ON incidents (start_date, end_date);
CREATE INDEX ix_inc_status ON incidents (status, level);

CREATE TABLE anomalies (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,   -- API may expose as 'a_' || id
    merchant_id   TEXT NOT NULL REFERENCES merchants(merchant_id),
    date          TEXT NOT NULL,
    score         REAL NOT NULL,
    level         TEXT NOT NULL CHECK (level IN ('Critical','High','Medium','Low')),
    type          TEXT NOT NULL CHECK (type IN
                    ('sudden_drop','surge','rejection_rise','interruption','atypical','gradual_decline')),
    indicator     TEXT NOT NULL,
    observed      REAL NOT NULL,
    expected      REAL NOT NULL,
    ratio         REAL,
    change_pct    REAL,
    impact_dzd    REAL NOT NULL DEFAULT 0,             -- ESTIMATED impact, never "confirmed loss"
    impact_txn    INTEGER NOT NULL DEFAULT 0,
    impact_method TEXT,                                -- e.g. 'expected_minus_observed'
    episode_start TEXT,                                -- gradual_decline: start of the drift
    factors_json  TEXT CHECK (factors_json IS NULL OR json_valid(factors_json)),
    explanation   TEXT NOT NULL,
    confidence    TEXT NOT NULL CHECK (confidence IN ('high','medium','low')),
    is_flagged    INTEGER NOT NULL,                    -- 0 = watch item (below threshold)
    incident_id   INTEGER REFERENCES incidents(id) ON DELETE SET NULL,
    UNIQUE (merchant_id, date)
);
CREATE INDEX ix_an_date     ON anomalies (date);
CREATE INDEX ix_an_incident ON anomalies (incident_id);
CREATE INDEX ix_an_level    ON anomalies (level, date);

-- ---------------------------------------------------------------------
-- 5. Operator actions, health, extensions
-- ---------------------------------------------------------------------
-- Overlay only: raw data and detections are never changed.
CREATE TABLE status_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id INTEGER NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    event_type  TEXT NOT NULL CHECK (event_type IN ('status_change','notify_draft')),
    status      TEXT CHECK (status IS NULL OR status IN
                    ('Active','Acknowledged','Recovering','Resolved','Dismissed')),
    actor       TEXT,
    note        TEXT,
    payload_json TEXT CHECK (payload_json IS NULL OR json_valid(payload_json)), -- draft text, recipient, language
    ts          TEXT NOT NULL
);
CREATE INDEX ix_se_incident ON status_events (incident_id, ts);

-- Needed for the home banner ("vs last week") and the replay page
CREATE TABLE merchant_health_daily (
    merchant_id       TEXT NOT NULL REFERENCES merchants(merchant_id),
    date              TEXT NOT NULL,
    score             REAL NOT NULL,           -- 100 - activity - rejection - severity
    activity_penalty  REAL NOT NULL,
    rejection_penalty REAL NOT NULL,
    severity_penalty  REAL NOT NULL,
    PRIMARY KEY (merchant_id, date)
);

CREATE TABLE forecasts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    scope        TEXT NOT NULL CHECK (scope IN ('network','merchant')),
    merchant_id  TEXT REFERENCES merchants(merchant_id),   -- NULL for network
    metric       TEXT NOT NULL CHECK (metric IN ('txn_count','amount')),
    date         TEXT NOT NULL,
    yhat         REAL NOT NULL,
    lower        REAL NOT NULL,
    upper        REAL NOT NULL,
    alert        TEXT CHECK (alert IS NULL OR alert IN ('expected_drop','capacity_peak')),
    generated_at TEXT NOT NULL,
    CHECK ((scope = 'network' AND merchant_id IS NULL) OR (scope = 'merchant' AND merchant_id IS NOT NULL))
);
CREATE UNIQUE INDEX ux_forecast ON forecasts (scope, COALESCE(merchant_id,''), metric, date);

CREATE TABLE signatures (
    anomaly_id  INTEGER PRIMARY KEY REFERENCES anomalies(id) ON DELETE CASCADE,
    vector_json TEXT NOT NULL CHECK (json_valid(vector_json))
);

CREATE TABLE chat_log (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    asked_at      TEXT NOT NULL,
    question      TEXT NOT NULL,
    lang          TEXT,
    intent        TEXT,
    evidence_json TEXT CHECK (evidence_json IS NULL OR json_valid(evidence_json)),
    answer        TEXT,
    refused       INTEGER NOT NULL DEFAULT 0,
    refuse_reason TEXT
);
