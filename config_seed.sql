-- =====================================================================
-- SATIM Payment Anomaly Intelligence - Seed Configuration
-- Populates the config table with default system thresholds, rules,
-- weights, and decision-support playbooks (Build Spec Sections 5, 13, 14).
-- The threshold row is omitted here and is written by the pipeline after validation.
-- =====================================================================

INSERT OR REPLACE INTO config (key, value, description) VALUES
(
    'cluster_min_size',
    '5',
    'Minimum anomaly count required to form a cluster under HDBSCAN; smaller groupings are treated as noise.'
),
(
    'cluster_k_range',
    '[3, 8]',
    'Evaluation search range for target cluster counts when validating clustering quality and baseline comparison.'
),
(
    'segment_k',
    '[4, 6]',
    'Permissible cluster range for merchant behavioral segmentation to establish homogeneous peer reference cohorts.'
),
(
    'holiday_window_days',
    '2',
    'Lead and lag window in days surrounding national holidays to capture holiday-driven payment shifts.'
),
(
    'compare_p',
    '0.05',
    'Statistical significance threshold (p-value) required to flag comparative divergence against peer baselines.'
),
(
    'compare_min_effect',
    '0.15',
    'Minimum relative effect size (15%) required before surfacing comparison insights to prevent trivial alerts.'
),
(
    'compare_min_days',
    '14',
    'Minimum active merchant history in days required before running comparative peer evaluation.'
),
(
    'level_bands',
    '{"critical_score": 0.85, "critical_impact_top_pct": 10, "high_score": 0.7, "low_watch_margin": 0.1}',
    'Score cutoffs and top financial impact percentiles governing severity assignment (Critical, High, Medium, Low).'
),
(
    'new_merchant_rules',
    '{"min_active_days": 14, "threshold_increase": 0.1}',
    'Cold-start parameters: flags merchants with under 14 active days and raises their detection threshold by 0.1 to avoid false alarms.'
),
(
    'priority_weights',
    '{"impact": 0.40, "urgency": 0.25, "confidence": 0.20, "actionability": 0.15, "urgency_ongoing": 1.0, "urgency_ended": 0.3}',
    'Linear decision weights used to calculate composite incident priority ranking across operational dimensions.'
),
(
    'cluster_actionability',
    '{"bonus": 0.2, "cap": 1.0, "recurring_min_weeks": 3}',
    'Actionability boost (+0.2, capped at 1.0) awarded to incidents whose cluster has recurred over 3 or more separate weeks.'
),
(
    'status_rules',
    '{"recovering_ratio": 0.8, "resolved_normal_days": 2, "normal_rejection_margin": 0.05}',
    'Operational lifecycle rules: status transitions to Recovering when activity exceeds 0.8 of expected (or rejection rate within expected + 0.05 margin), and Resolved after 2 consecutive normal days.'
),
(
    'health_score',
    '{"max_activity_penalty": 40, "max_rejection_penalty": 30, "max_severity_penalty": 30, "severity_points": {"Critical": 30, "High": 20, "Medium": 10}, "green_min": 80, "amber_min": 50, "rejection_excess_full": 0.20, "window_days": 7}',
    'Scoring model parameters for merchant health (0-100) over a 7-day rolling window combining activity ratio penalties, rejection excess (full penalty at 0.20 excess), and recent incident severity.'
),
(
    'impact_rules',
    '{"atypical_impact_mode": "zero", "high_volume_percentile": 75}',
    'Financial impact rules: atypical anomalies default to zero impact pending team decision, and high-volume merchants are identified above the 75th percentile of mean daily volume.'
),
(
    'confidence_rules',
    '{"high_min_days": 28, "medium_min_days": 14, "peer_reference_max": "low", "values": {"high": 1.0, "medium": 0.7, "low": 0.4}}',
    'Confidence tiers based on active history days before anomaly date (28+ high, 14+ medium), capped at low when peer reference is used, with numeric weights for priority scoring.'
),
(
    'incident_grouping',
    '{"max_gap_days": 1, "systemic_min_merchants": 3, "warn_span_days": 14}',
    'Incident grouping thresholds: merges same-direction anomalies within 1 day gap, promotes 3+ merchants to systemic scope, and warns on chained incidents exceeding 14 days.'
),
(
    'playbook',
    '{"channel-wide rejection rise": {"who_acts": "Network operations", "first_actions": ["Check gateway status for the channel", "Compare decline codes", "Inform acquiring banks"]}, "single rejection rise": {"who_acts": "Merchant support and acquiring bank", "first_actions": ["Check the terminal and the acquirer link", "Ask merchant about recent changes", "Compare with a healthy peer (page P13)"]}, "single interruption": {"who_acts": "Merchant support", "first_actions": ["Call the merchant", "Check terminal power and connectivity", "Compare with a healthy peer (page P13)"]}, "category-wide interruption": {"who_acts": "Network operations", "first_actions": ["Check regional or category outage", "Compare affected merchants"]}, "single drop": {"who_acts": "Merchant support", "first_actions": ["Confirm opening hours or a known incident", "Compare with a healthy peer (page P13)"]}, "surge": {"who_acts": "Capacity monitoring", "first_actions": ["Check capacity headroom", "Check for a known promotion", "Compare with a healthy peer (page P13)"]}, "gradual decline": {"who_acts": "Account management", "first_actions": ["Plan a merchant check-in", "Compare with a healthy peer (page P13)"]}, "atypical": {"who_acts": "Analyst review", "first_actions": ["Open the evidence drawer and decide", "Compare with a healthy peer (page P13)"]}, "holiday_related": {"who_acts": "Analyst review", "first_actions": ["Confirm the holiday effect on peers before contacting anyone", "Keep watching until two normal days have passed"]}}',
    'Operational decision matrix mapping scope and type to responsible units and recommended first actions.'
),
(
    'value_case',
    '{"review_minutes_per_alert": null, "analyst_cost_per_minute": null, "minutes_saved_per_incident_by_peer_compare": null, "days_saved_per_incident": null, "avg_impact_per_day_avoided": null}',
    'Placeholder assumptions for the B3 value case. The team must fill these with labelled numbers; the jury can change them.'
),
(
    'summary_status_rules',
    '{"disrupted_min_active_critical": 1, "watch_min_active_incidents": 1}',
    'Team assumption (to confirm): network status is Disrupted when at least 1 active Critical incident exists, Watch when any active incident exists, otherwise Stable.'
),
(
    'summary_forecast_rules',
    '{"horizon_days": 7, "min_alert_level": "likely", "merchant_alert_min_count": 3}',
    'Team assumption (to confirm): executive summary highlights the earliest non-low-history look-ahead alert within 7 days at or above min_alert_level, preferring network alerts or >=3 merchant alerts.'
),
(
    'holiday_peer_share_min',
    '0.5',
    'Minimum share of active category peers that must shift the same way (0.5 = majority) for an anomaly in a holiday window to be tagged holiday_related.'
),
(
    'holiday_peer_shift_ratio',
    '{"down_max": 0.85, "up_min": 1.15}',
    'Ratio bounds (observed / expected txn_count) defining when a peer counts as shifted down (<= 0.85) or up (>= 1.15) on a holiday.'
),
(
    'holiday_effect_min_window_days',
    '3',
    'Minimum number of holiday-window days with a usable ratio_count required to compute holiday_data; below 3 days the merchant row falls back to weekend_proxy.'
);
