-- =====================================================================
-- SATIM Payment Anomaly Intelligence - SQLite schema (Build Spec v2 + Sections 13 & 14)
-- The whole database is rebuilt by `make pipeline`. Raw CSVs stay in data/raw.
-- Rules: the card column is never stored, dates are ISO text (YYYY-MM-DD),
-- JSON columns hold computed evidence, every value is written by the pipeline.
-- Run these pragmas on EVERY connection (foreign keys are off by default in SQLite).
--
-- Load order: merchants first (built from merchant_day), then calendar,
-- merchant_day, merchant_day_expected, transactions_clean, merchant_channel_day, network_day,
-- merchant_day_scores, anomaly_clusters, incidents, anomalies, forecasts, look_ahead, the rest.
-- =====================================================================
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

-- ---------------------------------------------------------------------
-- CSV-to-Schema Column Mapping (for anomalies.csv / v_anomalies_export):
--   CSV Column            Source Expression / Column
--   --------------------  ---------------------------------------------
--   id                    a.id
--   merchant_id           s.merchant_id
--   date                  s.date
--   anomaly_score         s.anomaly_score
--   is_anomaly            s.is_anomaly
--   anomaly_type          a.type
--   severity              a.level
--   confidence            a.confidence
--   indicator             a.indicator
--   observed_value        a.observed
--   expected_value        a.expected
--   deviation             a.change_pct (signed % versus expected)
--   impact_dzd            a.impact_dzd
--   impact_txn            a.impact_txn
--   contributing_factors  a.factors_json
--   explanation           a.explanation
--   recommended_action    COALESCE(a.recommended_action, i.who_acts || ': ' || json_extract(i.first_actions_json, '$[0]'))
-- ---------------------------------------------------------------------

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
-- Extended keys: cluster_min_size, cluster_k_range, segment_k, holiday_window_days, compare_p, compare_min_effect
-- Note: value must be valid JSON (a plain string must be quoted, e.g. "gradient_boosting").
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

-- Metrics, PR curve, rejected alternative, blind spots, backtest, validation splits,
-- 'clustering' (silhouette, ARI across the two time splits), 'holiday_effect'
CREATE TABLE eval_results (
    name         TEXT PRIMARY KEY,             -- 'metrics','pr_curve','alternative','blind_spots','backtest','clustering','holiday_effect'
    payload_json TEXT NOT NULL CHECK (json_valid(payload_json)),
    created_at   TEXT NOT NULL
);

-- The calendar must extend at least 7 days past data_as_of (forecast shading, holiday banner).
CREATE TABLE calendar (
    date             TEXT PRIMARY KEY,
    weekday          INTEGER NOT NULL,             -- 0 = Monday
    day_type         TEXT NOT NULL CHECK (day_type IN ('working','friday','saturday','holiday')),
    is_weekend       INTEGER NOT NULL,
    is_holiday       INTEGER NOT NULL DEFAULT 0,
    holiday_name     TEXT,
    source           TEXT,                         -- public calendar citation
    holiday_distance INTEGER CHECK (holiday_distance IS NULL OR holiday_distance BETWEEN -3 AND 3), -- signed days to nearest holiday, clipped
    holiday_window   INTEGER NOT NULL DEFAULT 0,   -- within 2 days of a holiday
    month_bucket     TEXT CHECK (month_bucket IN ('start','middle','end')), -- days 1-10, 11-20, 21-end
    day_of_month     INTEGER,
    is_bridge_day    INTEGER NOT NULL DEFAULT 0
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

-- Merchant behavioral segmentation (Section 13: Clustering & Segments)
CREATE TABLE merchant_segments (
    merchant_id      TEXT PRIMARY KEY REFERENCES merchants(merchant_id),
    segment_id       INTEGER NOT NULL,
    segment_name     TEXT NOT NULL,
    profile_json     TEXT NOT NULL CHECK (json_valid(profile_json)),
    reliability_hint TEXT
);
CREATE INDEX ix_ms_segment ON merchant_segments (segment_id);

CREATE TABLE transactions_clean (
    tx_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    merchant_id  TEXT NOT NULL REFERENCES merchants(merchant_id),
    ts           TEXT NOT NULL,
    date         TEXT NOT NULL,
    hour         INTEGER,                       -- NULL when source has no time part; derived from ts
    amount       REAL,                          -- NULL when missing
    channel      TEXT NOT NULL,
    status_group TEXT NOT NULL CHECK (status_group IN ('success','rejected','cancelled','other')),
    status_raw   TEXT NOT NULL,
    category     TEXT NOT NULL,
    is_refund    INTEGER NOT NULL DEFAULT 0,    -- negative amounts
    split        TEXT NOT NULL CHECK (split IN ('train','test')) -- export has no split column; loader derives it from date or from merchant_day.split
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
    merchant_id           TEXT NOT NULL REFERENCES merchants(merchant_id),
    date                  TEXT NOT NULL,
    split                 TEXT NOT NULL CHECK (split IN ('train','test')),
    day_type              TEXT NOT NULL,        -- loader derives from weekday (Friday -> 'friday', Saturday -> 'saturday', otherwise 'working', 'holiday' when is_holiday=1)
    txn_count             INTEGER NOT NULL,
    success_count         INTEGER NOT NULL,
    rejected_count        INTEGER NOT NULL,
    cancelled_count       INTEGER NOT NULL,
    rejection_rate        REAL,
    total_amount          REAL NOT NULL,
    success_amount        REAL NOT NULL,
    mean_amount           REAL,
    n_channels            INTEGER,
    zero_day              INTEGER NOT NULL,
    silent_gap_hours      REAL,                 -- longest_gap_hours in AI export; only when timestamps have a time part
    weekday               INTEGER NOT NULL,
    is_weekend            INTEGER NOT NULL,
    is_holiday            INTEGER NOT NULL DEFAULT 0, -- holiday calendar is not available yet
    days_since_first_seen INTEGER NOT NULL,
    holiday_name          TEXT,
    holiday_distance      INTEGER,
    holiday_window        INTEGER NOT NULL DEFAULT 0,
    month_bucket          TEXT,
    day_of_month          INTEGER,
    is_bridge_day         INTEGER NOT NULL DEFAULT 0,
    refunded_count        INTEGER NOT NULL DEFAULT 0,
    share_ecom            REAL,
    share_pos             REAL,
    share_mobile          REAL,
    share_nfc             REAL,
    share_transfer        REAL,
    share_unknown         REAL,
    PRIMARY KEY (merchant_id, date)
);
CREATE INDEX ix_md_date ON merchant_day (date);

-- Interim home for the AI's usual values until merchant_day_scores can be loaded; then merge and drop.
CREATE TABLE merchant_day_expected (
    merchant_id         TEXT NOT NULL REFERENCES merchants(merchant_id),
    date                TEXT NOT NULL,
    expected_count      REAL,
    expected_amount     REAL,
    expected_rej_rate   REAL,
    uses_peer_reference INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (merchant_id, date)
);
CREATE INDEX ix_mde_date ON merchant_day_expected (date);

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
--    This table must hold a row for EVERY merchant-day (711 test rows), not only flagged ones.
-- ---------------------------------------------------------------------
CREATE TABLE merchant_day_scores (
    merchant_id         TEXT NOT NULL REFERENCES merchants(merchant_id),
    date                TEXT NOT NULL,
    split               TEXT NOT NULL CHECK (split IN ('train','test')),
    score_source        TEXT NOT NULL CHECK (score_source IN ('out_of_fold','test')),
    baseline_source     TEXT NOT NULL CHECK (baseline_source IN ('own_history','peers','network')), -- uses_peer_reference = 1 -> 'peers', else 'own_history'
    baseline_confidence TEXT NOT NULL CHECK (baseline_confidence IN ('high','medium','low')),       -- NOT NULL, derived by loader from days_since_first_seen
    baseline_window_start TEXT,                -- evidence drawer: baseline window used
    baseline_window_end   TEXT,
    expected_count      REAL,
    lower_count         REAL,                  -- must be exported by the AI side (normal band for the charts)
    upper_count         REAL,                  -- must be exported by the AI side (normal band for the charts)
    expected_amount     REAL,
    expected_rej_rate   REAL,
    ratio_count         REAL,
    ratio_amount        REAL,
    z_count             REAL,
    z_amount            REAL,
    z_rej               REAL,
    rej_delta           REAL,
    rule_score          REAL,                  -- nullable (detector is One-Class SVM with no rule score)
    model_prob          REAL,
    anomaly_score       REAL NOT NULL,         -- AI score 0 to 1, 0.5 = flag threshold, not a probability
    is_anomaly          INTEGER NOT NULL,      -- score above threshold
    features_json       TEXT CHECK (features_json IS NULL OR json_valid(features_json)),
    PRIMARY KEY (merchant_id, date)
);
CREATE INDEX ix_mds_date ON merchant_day_scores (date);

-- Anomaly clusters (Section 13: Clustering).
-- Production K-means assignments include outlier flags in stats_json.
CREATE TABLE anomaly_clusters (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    size          INTEGER NOT NULL,
    share         REAL,
    stats_json    TEXT CHECK (stats_json IS NULL OR json_valid(stats_json)), -- quality, defining features, members, outliers, recurrence weeks
    centroid_json TEXT CHECK (centroid_json IS NULL OR json_valid(centroid_json)),
    holiday_lift  REAL,
    algorithm     TEXT                          -- 'hdbscan' or 'kmeans'
);

-- Incidents group related flagged anomalies.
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
    recovered_on     TEXT,                     -- used by similar cases ("how it ended")
    cluster_id       INTEGER REFERENCES anomaly_clusters(id) ON DELETE SET NULL,  -- dominant cluster of member anomalies
    holiday_related  INTEGER NOT NULL DEFAULT 0,                                  -- peers shifted the same way; playbook switches to Analyst review
    level_before_adjust TEXT                                                      -- set only when the level was lowered one step because the item is holiday-related; NULL otherwise
);
CREATE INDEX ix_inc_dates   ON incidents (start_date, end_date);
CREATE INDEX ix_inc_status  ON incidents (status, level);
CREATE INDEX ix_inc_cluster ON incidents (cluster_id);

-- Note: The specification lists an incident_anomalies table, but this schema
-- uses anomalies.incident_id instead because each anomaly belongs to at most one incident.
CREATE TABLE anomalies (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,   -- API may expose as 'a_' || id
    merchant_id          TEXT NOT NULL REFERENCES merchants(merchant_id),
    date                 TEXT NOT NULL,
    score                REAL NOT NULL,
    level                TEXT NOT NULL CHECK (level IN ('Critical','High','Medium','Low')),
    level_before_adjust  TEXT,                                -- set only when the level was lowered one step because the item is holiday-related; NULL otherwise
    -- Pipeline must map real anomaly_type values from y_train_labels.csv / detector_type onto these 6 canonical types
    type                 TEXT NOT NULL CHECK (type IN
                           ('sudden_drop','surge','rejection_rise','interruption','atypical','gradual_decline')),
    detector_type        TEXT,                                -- raw detector type name exported by AI; canonical type is mapped from it (e.g. model_pattern -> atypical)
    indicator            TEXT,                                -- nullable: rows with detector_type='model_pattern' have no indicator
    observed             REAL,                                -- nullable: rows with detector_type='model_pattern' have no observed value
    expected             REAL,                                -- nullable: rows with detector_type='model_pattern' have no expected value
    ratio                REAL,
    change_pct           REAL,                                -- CSV 'deviation' = change_pct (signed % versus expected)
    impact_dzd           REAL NOT NULL DEFAULT 0,             -- ESTIMATED impact, never "confirmed loss"
    impact_txn           INTEGER NOT NULL DEFAULT 0,
    impact_method        TEXT,                                -- e.g. 'expected_minus_observed'
    episode_start        TEXT,                                -- gradual_decline: start of the drift
    factors_json         TEXT CHECK (factors_json IS NULL OR json_valid(factors_json)),
    explanation          TEXT NOT NULL,
    recommended_action   TEXT,                                -- Specific recommended action, falls back to incident playbook
    confidence           TEXT NOT NULL CHECK (confidence IN ('high','medium','low')), -- Categorical confidence (high/medium/low)
    confidence_score     REAL,                                -- Numeric confidence score (0-1), in case CSV export requires a number
    detector_agreement   TEXT CHECK (detector_agreement IS NULL OR detector_agreement IN ('both','one')), -- from AI export column confidence (high -> 'both', review -> 'one'); NOT the same as confidence computed from history length
    is_flagged           INTEGER NOT NULL,                    -- 0 = watch item (below threshold)
    incident_id          INTEGER REFERENCES incidents(id) ON DELETE SET NULL,
    cluster_id           INTEGER REFERENCES anomaly_clusters(id) ON DELETE SET NULL,
    holiday_window       INTEGER NOT NULL DEFAULT 0,
    holiday_related      INTEGER NOT NULL DEFAULT 0,          -- most peers shifted the same way
    month_bucket         TEXT,
    day_type             TEXT,
    duration_days        INTEGER,
    dominant_channel     TEXT,
    peer_share_deviating REAL,
    UNIQUE (merchant_id, date)
);
CREATE INDEX ix_an_date     ON anomalies (date);
CREATE INDEX ix_an_incident ON anomalies (incident_id);
CREATE INDEX ix_an_level    ON anomalies (level, date);
CREATE INDEX ix_an_cluster  ON anomalies (cluster_id);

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
    merchant_id  TEXT REFERENCES merchants(merchant_id),   -- NULL for network (loader must convert empty merchant_id to NULL)
    metric       TEXT NOT NULL CHECK (metric IN ('txn_count','amount','rejection_rate')), -- loader maps transaction_count -> txn_count, total_amount -> amount, rejection_rate -> rejection_rate
    date         TEXT NOT NULL,
    yhat         REAL NOT NULL,
    lower        REAL NOT NULL,
    upper        REAL NOT NULL,
    alert        TEXT CHECK (alert IS NULL OR alert IN ('expected_drop','capacity_peak')),
    generated_at TEXT NOT NULL,
    method       TEXT,
    low_history  INTEGER NOT NULL DEFAULT 0,
    CHECK ((scope = 'network' AND merchant_id IS NULL) OR (scope = 'merchant' AND merchant_id IS NOT NULL))
);
CREATE UNIQUE INDEX ux_forecast ON forecasts (scope, COALESCE(merchant_id,''), metric, date);

-- Weak early-warning signal, shown as a "watch list", not as incidents.
CREATE TABLE look_ahead (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    scope           TEXT NOT NULL CHECK (scope IN ('network','merchant')),
    merchant_id     TEXT REFERENCES merchants(merchant_id),
    target          TEXT NOT NULL CHECK (target IN ('txn_count','amount')),
    date            TEXT NOT NULL,
    expected        REAL,
    lower           REAL,
    upper           REAL,
    normal_low      REAL,
    normal_high     REAL,
    p_below_normal  REAL,
    p_above_normal  REAL,
    alert           TEXT NOT NULL DEFAULT 'none' CHECK (alert IN ('none','expected_drop','capacity_peak')),
    alert_level     TEXT CHECK (alert_level IS NULL OR alert_level IN ('watch','likely')),
    low_history     INTEGER NOT NULL DEFAULT 0,
    message         TEXT,
    generated_from  TEXT NOT NULL,
    CHECK ((scope = 'network' AND merchant_id IS NULL) OR (scope = 'merchant' AND merchant_id IS NOT NULL))
);
CREATE UNIQUE INDEX ux_look_ahead ON look_ahead (scope, COALESCE(merchant_id,''), target, date);
CREATE INDEX ix_look_ahead_alert ON look_ahead (alert, date);

-- Holiday effects quantification (Section 13: Time-Context & Calendar Effects)
CREATE TABLE holiday_effect (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    scope                TEXT NOT NULL CHECK (scope IN ('network','merchant')),
    merchant_id          TEXT REFERENCES merchants(merchant_id),   -- NULL for network
    normal_median        REAL,
    holiday_median       REAL,
    effect               REAL,
    anomaly_rate_normal  REAL,
    anomaly_rate_holiday REAL,
    mean_size_normal     REAL,
    mean_size_holiday    REAL,
    amplification        REAL,
    data_source          TEXT NOT NULL CHECK (data_source IN ('holiday_data','weekend_proxy','peer_shift')),
    note                 TEXT,
    CHECK ((scope = 'network' AND merchant_id IS NULL) OR (scope = 'merchant' AND merchant_id IS NOT NULL))
);
CREATE UNIQUE INDEX ux_holiday_effect ON holiday_effect (scope, COALESCE(merchant_id, ''));

-- Comparison cache (Section 14: Comparison).
-- Cleared on each pipeline run.
CREATE TABLE compare_cache (
    key          TEXT PRIMARY KEY,
    json         TEXT NOT NULL CHECK (json_valid(json)),
    generated_at TEXT NOT NULL
);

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

-- ---------------------------------------------------------------------
-- 6. Export Views
-- ---------------------------------------------------------------------
-- View for test prediction export (matches anomalies.csv columns exactly, 711 rows for split='test')
CREATE VIEW v_anomalies_export AS
SELECT
    a.id                                                                                             AS id,
    s.merchant_id                                                                                    AS merchant_id,
    s.date                                                                                           AS date,
    s.anomaly_score                                                                                  AS anomaly_score,
    s.is_anomaly                                                                                     AS is_anomaly,
    a.type                                                                                           AS anomaly_type,
    a.level                                                                                          AS severity,
    a.confidence                                                                                     AS confidence,
    a.indicator                                                                                      AS indicator,
    a.observed                                                                                       AS observed_value,
    a.expected                                                                                       AS expected_value,
    a.change_pct                                                                                     AS deviation,
    a.impact_dzd                                                                                     AS impact_dzd,
    a.impact_txn                                                                                     AS impact_txn,
    a.factors_json                                                                                   AS contributing_factors,
    a.explanation                                                                                    AS explanation,
    COALESCE(a.recommended_action, i.who_acts || ': ' || json_extract(i.first_actions_json, '$[0]')) AS recommended_action
FROM merchant_day_scores s
LEFT JOIN anomalies a
    ON a.merchant_id = s.merchant_id AND a.date = s.date
LEFT JOIN incidents i
    ON i.id = a.incident_id
WHERE s.split = 'test'
ORDER BY s.merchant_id, s.date;

-- View for dashboard CSV export (all splits: train + test)
CREATE VIEW v_anomalies_export_all AS
SELECT
    a.id                                                                                             AS id,
    s.merchant_id                                                                                    AS merchant_id,
    s.date                                                                                           AS date,
    s.anomaly_score                                                                                  AS anomaly_score,
    s.is_anomaly                                                                                     AS is_anomaly,
    a.type                                                                                           AS anomaly_type,
    a.level                                                                                          AS severity,
    a.confidence                                                                                     AS confidence,
    a.indicator                                                                                      AS indicator,
    a.observed                                                                                       AS observed_value,
    a.expected                                                                                       AS expected_value,
    a.change_pct                                                                                     AS deviation,
    a.impact_dzd                                                                                     AS impact_dzd,
    a.impact_txn                                                                                     AS impact_txn,
    a.factors_json                                                                                   AS contributing_factors,
    a.explanation                                                                                    AS explanation,
    COALESCE(a.recommended_action, i.who_acts || ': ' || json_extract(i.first_actions_json, '$[0]')) AS recommended_action
FROM merchant_day_scores s
LEFT JOIN anomalies a
    ON a.merchant_id = s.merchant_id AND a.date = s.date
LEFT JOIN incidents i
    ON i.id = a.incident_id
ORDER BY s.merchant_id, s.date;

-- =====================================================================
-- 7. AI feature merge: additive tables only. Nothing above this line is
-- changed. Every detection/label/score stays exactly as produced by the
-- existing pipeline -- these tables are informational, read-only
-- simulations, or an append-only operator log; see each task's pipeline
-- module docstring for the "never changes X" guarantee it keeps.
-- =====================================================================

-- Task A: new-merchant cold-start baseline. Informational only -- never
-- changes merchant_day_scores/anomalies for the merchant it estimates.
CREATE TABLE new_merchant_estimates (
    merchant_id      TEXT NOT NULL REFERENCES merchants(merchant_id),
    date             TEXT NOT NULL,
    active_days      INTEGER NOT NULL,
    own_weight       REAL NOT NULL,
    method           TEXT NOT NULL,
    category         TEXT,
    neighbours_json  TEXT NOT NULL CHECK (json_valid(neighbours_json)),
    usual_count      REAL NOT NULL,
    usual_amount     REAL NOT NULL,
    low_confidence   INTEGER NOT NULL,
    explanation      TEXT NOT NULL,
    PRIMARY KEY (merchant_id, date)
);

-- Task A (business rule, same cold-start area): contactless limit watch list.
CREATE TABLE contactless_alerts (
    merchant_id     TEXT PRIMARY KEY REFERENCES merchants(merchant_id),
    rank            INTEGER NOT NULL,
    queue_category  TEXT NOT NULL,
    payments        INTEGER NOT NULL,
    first_date      TEXT NOT NULL,
    last_date       TEXT NOT NULL,
    highest_amount  REAL NOT NULL,
    total_amount    REAL NOT NULL,
    recent_payments INTEGER NOT NULL,
    recent_amount   REAL NOT NULL,
    other_attempts  INTEGER NOT NULL,
    status          TEXT NOT NULL CHECK (status IN ('unconfirmed_draft')),
    limit_dzd       REAL NOT NULL,
    message_en      TEXT NOT NULL,
    message_fr      TEXT NOT NULL
);

-- Task B: multi-merchant outage detector. One row per shared incident still
-- standing after merge_same_date; absorbed candidates are in
-- shared_incident_notes. Never changes any per-merchant flag --
-- linked_anomaly_ids/n_linked_flags are reporting only.
CREATE TABLE shared_incidents (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    date                    TEXT NOT NULL,
    scope                   TEXT NOT NULL CHECK (scope IN ('channel', 'category')),
    value                   TEXT NOT NULL,
    observed_rate           REAL NOT NULL,
    usual_rate              REAL NOT NULL,
    n_affected              INTEGER NOT NULL,
    n_active_merchants      INTEGER NOT NULL,
    affected_share          REAL NOT NULL,
    affected_merchants_json TEXT NOT NULL CHECK (json_valid(affected_merchants_json)),
    explanation             TEXT NOT NULL,
    linked_anomaly_ids_json TEXT NOT NULL CHECK (json_valid(linked_anomaly_ids_json)),
    n_linked_flags          INTEGER NOT NULL,
    incident_id             INTEGER REFERENCES incidents(id)
);
CREATE INDEX ix_si_date ON shared_incidents (date);
CREATE TABLE shared_incident_notes (
    date               TEXT NOT NULL,
    scope              TEXT NOT NULL,
    value              TEXT NOT NULL,
    included_in_scope  TEXT NOT NULL,
    included_in_value  TEXT NOT NULL
);

-- Task D: slow degradation warning. One row per episode. Never sets
-- is_anomaly and is never counted as a daily flag -- a separate,
-- slower-moving signal.
CREATE TABLE slow_degradation_warnings (
    id                        INTEGER PRIMARY KEY AUTOINCREMENT,
    merchant_id               TEXT NOT NULL REFERENCES merchants(merchant_id),
    start_date                TEXT NOT NULL,
    end_date                  TEXT NOT NULL,
    worst_signal              TEXT NOT NULL CHECK (worst_signal IN ('volume', 'declines', 'amount')),
    ratio_now                 REAL NOT NULL,
    slope_7                   REAL NOT NULL,
    projected_ratio_in_7_days REAL NOT NULL,
    explanation               TEXT NOT NULL
);
CREATE INDEX ix_sdw_merchant ON slow_degradation_warnings (merchant_id);

-- Task F: alert threshold simulator. Read-only view over out-of-fold scores
-- on REAL LABELLED TRAINING DAYS only (synthetic = 0), plus a clearly
-- marked synthetic illustration (synthetic = 1). Never changes the saved
-- threshold, is_anomaly or anomaly_score.
CREATE TABLE threshold_simulation (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    synthetic          INTEGER NOT NULL CHECK (synthetic IN (0, 1)),
    unit_threshold     REAL NOT NULL,
    raw_threshold      REAL NOT NULL,
    is_saved_threshold INTEGER NOT NULL CHECK (is_saved_threshold IN (0, 1)),
    alerts             INTEGER NOT NULL,
    true_found         INTEGER NOT NULL,
    missed             INTEGER NOT NULL,
    false_alarms       INTEGER NOT NULL,
    precision          REAL NOT NULL,
    recall             REAL NOT NULL,
    episode_precision  REAL,
    episode_recall     REAL,
    review_minutes     REAL NOT NULL
);

-- Task G: operator feedback. Append-only log, separate from the incident
-- status lifecycle (status_events). Never changes is_anomaly/anomaly_score;
-- only nudges incident priority_score by a small configured weight.
CREATE TABLE anomaly_feedback (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    anomaly_id  INTEGER NOT NULL REFERENCES anomalies(id),
    action      TEXT NOT NULL CHECK (action IN ('confirm', 'dismiss', 'undo')),
    reason      TEXT,
    actor       TEXT,
    ts          TEXT NOT NULL
);
CREATE INDEX ix_af_anomaly ON anomaly_feedback (anomaly_id);
