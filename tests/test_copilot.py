from ai_usage_tray.providers import copilot

RESET = "2027-01-01T00:00:00.000Z"


def fake(monkeypatch, snapshots, plan="individual"):
    monkeypatch.setattr(copilot, "get_json", lambda *a, **k: {
        "copilot_plan": plan, "quota_reset_date_utc": RESET, "quota_snapshots": snapshots})
    return copilot.Copilot({"token": "gho_test"}).fetch()


def test_limited_plan_shows_premium_requests_as_a_bar(monkeypatch):
    r = fake(monkeypatch, {
        "premium_interactions": {"unlimited": False, "entitlement": 300, "remaining": 60,
                                 "percent_remaining": 20.0, "overage_count": 0},
        "chat": {"unlimited": True, "credits_used": 0},
        "completions": {"unlimited": True, "credits_used": 0},
    })
    [w] = r.windows
    assert w.label == "Premium requests" and w.used_percent == 80.0
    assert w.detail == "240 of 300 used"
    assert w.window_seconds == 31 * 86400  # Dec 1 -> Jan 1
    assert r.metrics == [] and r.plan == "Individual"


def test_unlimited_business_plan_reports_credits_used(monkeypatch):
    r = fake(monkeypatch, {
        "premium_interactions": {"unlimited": True, "credits_used": 397},
        "chat": {"unlimited": True, "credits_used": 0},
        "completions": {"unlimited": True, "credits_used": 0},
    }, plan="business")
    assert r.windows == []
    [m] = r.metrics
    assert m.value == "Unlimited" and m.detail.startswith("397 credits used this month")
    assert r.plan == "Business"


def test_overage_is_mentioned(monkeypatch):
    r = fake(monkeypatch, {"premium_interactions": {
        "unlimited": False, "entitlement": 50, "remaining": 0, "percent_remaining": 0.0, "overage_count": 12}})
    assert r.windows[0].detail == "50 of 50 used + 12 over the limit"
