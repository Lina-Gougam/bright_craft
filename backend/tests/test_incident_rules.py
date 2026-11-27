from app.services.incident_rules import (
    auto_status_as_of,
    compute_impact_percentiles,
    lookup_playbook,
    priority_components,
    rank_incidents,
)

WEIGHTS = {
    "impact": 0.40,
    "urgency": 0.25,
    "confidence": 0.20,
    "actionability": 0.15,
    "urgency_ongoing": 1.0,
    "urgency_ended": 0.3,
}

STATUS_RULES = {
    "recovering_ratio": 0.8,
    "resolved_normal_days": 2,
    "normal_rejection_margin": 0.05,
}

PLAYBOOK = {
    "channel-wide rejection rise": {"who_acts": "NetOps", "first_actions": ["a"]},
    "single rejection rise": {"who_acts": "Support+Acq", "first_actions": ["b"]},
    "single interruption": {"who_acts": "Support", "first_actions": ["c"]},
    "category-wide interruption": {"who_acts": "NetOps", "first_actions": ["d"]},
    "single drop": {"who_acts": "Support", "first_actions": ["e"]},
    "surge": {"who_acts": "Capacity", "first_actions": ["f"]},
    "gradual decline": {"who_acts": "AccountMgmt", "first_actions": ["g"]},
    "atypical": {"who_acts": "Analyst", "first_actions": ["h"]},
    "holiday_related": {"who_acts": "AnalystHoliday", "first_actions": ["i"]},
}


def test_priority_impact_pct_ties_and_strict_ranking():
    incidents = [
        {"id": 1, "start_date": "2026-03-20", "type": "sudden_drop", "impact_dzd": 100.0, "confidence_score": 0.8, "status": "Active"},
        {"id": 2, "start_date": "2026-03-21", "type": "sudden_drop", "impact_dzd": 100.0, "confidence_score": 0.8, "status": "Active"},
        {"id": 3, "start_date": "2026-03-22", "type": "atypical",    "impact_dzd": 500.0, "confidence_score": 0.5, "status": "Resolved"},
    ]
    pcts = compute_impact_percentiles(incidents)
    # 100.0 has 0 lower and 2 equal -> (0 + 0.5*2)/3 = 0.333333
    # 500.0 has 2 lower and 1 equal -> (2 + 0.5*1)/3 = 0.833333
    assert abs(pcts[0] - 1 / 3) < 1e-5
    assert abs(pcts[2] - 2.5 / 3) < 1e-5

    for i, inc in enumerate(incidents):
        inc["impact_pct"] = pcts[i]

    c_atyp = priority_components(incidents[2], "2026-03-25", WEIGHTS)
    assert c_atyp["urgency"] == 0.3
    assert c_atyp["actionability"] == 0.5
    expected_p3 = 0.40 * c_atyp["impact_pct"] + 0.25 * 0.3 + 0.20 * 0.5 + 0.15 * 0.5
    assert abs(c_atyp["priority_score"] - expected_p3) < 1e-5

    ranked = rank_incidents(incidents, "2026-03-25", WEIGHTS)
    assert [r["rank"] for r in ranked] == [1, 2, 3]
    # Tie-break between id 1 and id 2 (same priority & impact): newer start_date (id=2, Mar 21) wins!
    assert ranked[0]["id"] == 2
    assert ranked[1]["id"] == 1
    assert ranked[2]["id"] == 3


def test_cluster_actionability_bonus_requires_recurring_cluster():
    weights = {
        **WEIGHTS,
        "cluster_actionability": {
            "bonus": 0.2,
            "cap": 1.0,
            "recurring_min_weeks": 3,
        },
    }
    incident = {
        "type": "atypical",
        "cluster_id": 1,
        "cluster_recurrence_weeks": 3,
    }

    assert priority_components(incident, "2026-03-25", weights)["actionability"] == 0.7
    incident["cluster_id"] = None
    assert priority_components(incident, "2026-03-25", weights)["actionability"] == 0.5
    incident["cluster_id"] = 1
    incident["cluster_recurrence_weeks"] = 2
    assert priority_components(incident, "2026-03-25", weights)["actionability"] == 0.5


def test_auto_status_as_of_transitions_and_resets():
    inc_down = {"end_date": "2026-03-20", "direction": "down", "merchants": ["M1"]}
    daily = {
        "2026-03-21": {"M1": {"txn_count": 9, "expected_count": 10}},   # normal (0.9 >= 0.8)
        "2026-03-22": {"M1": {"txn_count": 5, "expected_count": 10}},   # NOT normal -> resets run!
        "2026-03-23": {"M1": {"txn_count": 8, "expected_count": 10}},   # normal (0.8 >= 0.8)
        "2026-03-24": {"M1": {"txn_count": 10, "expected_count": 10}},  # normal
    }
    assert auto_status_as_of(inc_down, daily, "2026-03-20", STATUS_RULES) == ("Active", None)
    assert auto_status_as_of(inc_down, daily, "2026-03-21", STATUS_RULES) == ("Recovering", None)
    assert auto_status_as_of(inc_down, daily, "2026-03-22", STATUS_RULES) == ("Active", None)
    assert auto_status_as_of(inc_down, daily, "2026-03-23", STATUS_RULES) == ("Recovering", None)
    assert auto_status_as_of(inc_down, daily, "2026-03-24", STATUS_RULES) == ("Resolved", "2026-03-23")

    # Surge ('up'): normal when txn_count <= expected / 0.8 = 1.25 * expected
    inc_up = {"end_date": "2026-03-20", "direction": "up", "merchants": ["M1"]}
    daily_up = {
        "2026-03-21": {"M1": {"txn_count": 12, "expected_count": 10}},  # 12 <= 12.5 -> normal
        "2026-03-22": {"M1": {"txn_count": 11, "expected_count": 10}},  # normal
    }
    assert auto_status_as_of(inc_up, daily_up, "2026-03-22", STATUS_RULES) == ("Resolved", "2026-03-21")

    # Rejection ('rejections'): normal when rejection_rate <= expected + 0.05
    inc_rej = {"end_date": "2026-03-20", "direction": "rejections", "merchants": ["M1"]}
    daily_rej = {
        "2026-03-21": {"M1": {"rejection_rate": 0.06, "expected_rej_rate": 0.02}},  # 0.06 <= 0.07 -> normal
        "2026-03-22": {"M1": {"rejection_rate": 0.09, "expected_rej_rate": 0.02}},  # > 0.07 -> NOT normal
    }
    assert auto_status_as_of(inc_rej, daily_rej, "2026-03-21", STATUS_RULES) == ("Recovering", None)
    assert auto_status_as_of(inc_rej, daily_rej, "2026-03-22", STATUS_RULES) == ("Active", None)


def test_playbook_lookup_and_fallbacks():
    assert lookup_playbook("channel_wide", "rejection_rise", False, PLAYBOOK) == ("NetOps", ["a"], False)
    assert lookup_playbook("single", "rejection_rise", False, PLAYBOOK) == ("Support+Acq", ["b"], False)
    assert lookup_playbook("single", "interruption", False, PLAYBOOK) == ("Support", ["c"], False)
    assert lookup_playbook("category_wide", "interruption", False, PLAYBOOK) == ("NetOps", ["d"], False)
    assert lookup_playbook("single", "sudden_drop", False, PLAYBOOK) == ("Support", ["e"], False)
    assert lookup_playbook("channel_wide", "surge", False, PLAYBOOK) == ("Capacity", ["f"], False)
    assert lookup_playbook("single", "gradual_decline", False, PLAYBOOK) == ("AccountMgmt", ["g"], False)
    assert lookup_playbook("single", "atypical", False, PLAYBOOK) == ("Analyst", ["h"], False)
    assert lookup_playbook("single", "sudden_drop", True, PLAYBOOK) == ("AnalystHoliday", ["i"], False)

    # Fallbacks
    assert lookup_playbook("channel_wide", "sudden_drop", False, PLAYBOOK) == ("NetOps", ["d"], True)
    assert lookup_playbook("category_wide", "rejection_rise", False, PLAYBOOK) == ("Support+Acq", ["b"], True)
