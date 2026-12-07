from ai_usage_tray.alerts import AlertSettings, AlertTracker
from ai_usage_tray.models import Metric, ProviderUsage, Window

S = AlertSettings()


def usage(pct, resets_at=10_000, pid="claude"):
    return [ProviderUsage("Claude", windows=[Window("5-hour session", pct, resets_at, 18000)], provider_id=pid)]


def msgs(alerts):
    return [a.message for a in alerts]


def test_threshold_alerts_fire_once_each(tmp_path):
    t = AlertTracker(tmp_path / "a.json")
    assert t.check(usage(50), S, now=0) == []
    [a] = t.check(usage(82), S, now=0)
    assert "82% used" in a.message and not a.critical
    assert t.check(usage(85), S, now=0) == []
    [a] = t.check(usage(96), S, now=0)
    assert a.critical
    assert t.check(usage(99), S, now=0) == []


def test_jumping_past_both_thresholds_gives_one_alert(tmp_path):
    t = AlertTracker(tmp_path / "a.json")
    assert len(t.check(usage(97), S, now=0)) == 1


def test_reset_alert_only_after_high_usage(tmp_path):
    t = AlertTracker(tmp_path / "a.json")
    t.check(usage(85, resets_at=10_000), S, now=0)
    [a] = t.check(usage(2, resets_at=30_000), S, now=11_000)
    assert "has reset" in a.message
    # low-usage window resetting: no alert
    t2 = AlertTracker(tmp_path / "b.json")
    t2.check(usage(30, resets_at=10_000), S, now=0)
    assert t2.check(usage(0, resets_at=30_000), S, now=11_000) == []


def test_new_window_rearms_thresholds_and_jitter_does_not(tmp_path):
    t = AlertTracker(tmp_path / "a.json")
    t.check(usage(85, resets_at=10_000), S, now=0)
    assert t.check(usage(86, resets_at=10_000.4), S, now=0) == []  # jittery reset time
    t.check(usage(5, resets_at=30_000), S, now=11_000)
    assert len(t.check(usage(81, resets_at=30_000), S, now=12_000)) == 1


def test_state_survives_restart(tmp_path):
    AlertTracker(tmp_path / "a.json").check(usage(85), S, now=0)
    assert AlertTracker(tmp_path / "a.json").check(usage(85), S, now=0) == []


def test_metric_alerts_and_rearm(tmp_path):
    t = AlertTracker(tmp_path / "a.json")
    low = [ProviderUsage("DeepSeek", metrics=[Metric("Balance", "$1", alert="low")], provider_id="ds")]
    ok = [ProviderUsage("DeepSeek", metrics=[Metric("Balance", "$9")], provider_id="ds")]
    assert msgs(t.check(low, S)) == ["low"]
    assert t.check(low, S) == []
    t.check(ok, S)
    assert msgs(t.check(low, S)) == ["low"]


def test_disabled_and_stale_are_silent(tmp_path):
    t = AlertTracker(tmp_path / "a.json")
    assert t.check(usage(99), AlertSettings(enabled=False), now=0) == []
    stale = usage(99, pid="codex")
    stale[0].stale = True
    assert t.check(stale, S, now=0) == []


def test_settings_from_config():
    s = AlertSettings.from_config({"alerts": {"thresholds": [95, 50], "on_reset": False}})
    assert s.thresholds == (50.0, 95.0) and s.on_reset is False and s.enabled
