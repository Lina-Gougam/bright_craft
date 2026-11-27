// Dummy data for GET /evaluation. Delete this file once the backend is linked.
const curve = (pts) => pts.map(([recall, precision]) => ({ recall, precision }))

export function evaluationData() {
    return {
        metrics: { precision: 0.71, recall: 0.58, f1: 0.64, false_positive_rate: 0.021 },
        quality: {
            duplicates_removed: 214, missing_merchant_or_date: 37, invalid_dates: 12,
            missing_amounts: 96, negative_amounts: 58, zero_amounts: 23,
        },
        pr_curve: {
            chosen: curve([[0, .90], [.1, .88], [.2, .85], [.3, .81], [.4, .765], [.5, .715], [.6, .65], [.7, .55], [.8, .43], [.9, .28], [1, .12]]),
            rejected: curve([[0, .64], [.1, .60], [.2, .555], [.3, .51], [.4, .455], [.5, .40], [.6, .325], [.7, .21], [.8, .09], [.9, .08], [1, .08]]),
        },
        comparison: {
            chosen: { name: 'Rules + LightGBM', pr_auc: 0.69, episode_precision: 0.64 },
            rejected: { name: 'Isolation Forest', pr_auc: 0.38, episode_precision: 0.27 },
        },
        thresholds: {
            detection: 0.55, critical: { score: 0.85, top_impact_pct: 10 }, high: 0.70, medium: 0.55, low: [0.45, 0.55],
            review_minutes: 10, analyst_cost_per_minute: 25,
        },
        backtest: { mape: 0.094, coverage: 0.81 },
    }
}