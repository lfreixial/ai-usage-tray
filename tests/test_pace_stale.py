from ai_usage_tray.models import Metric, ProviderUsage, Window, keep_last_good

H = 3600


def test_elapsed_fraction():
    w = Window("5h", 50, resets_at=1000 + 4 * H, window_seconds=5 * H)
    assert abs(w.elapsed_fraction(now=1000) - 0.2) < 1e-9
    assert Window("x", 10).elapsed_fraction() is None


def test_runs_out_when_ahead_of_pace():
    # 1h into a 5h window with 50% used -> 100% after 2h, i.e. 1h from now
    w = Window("5h", 50, resets_at=1000 + 4 * H, window_seconds=5 * H)
    assert abs(w.runs_out_at(now=1000) - (1000 + H)) < 1


def test_no_warning_when_under_pace_or_too_early():
    assert Window("5h", 10, 1000 + 4 * H, 5 * H).runs_out_at(now=1000) is None  # 10% at 20% elapsed
    assert Window("wk", 30, 1000 + 7 * 86400 - 60, 7 * 86400).runs_out_at(now=1000) is None  # 1 min in


def test_failed_refresh_keeps_last_good_data():
    good = ProviderUsage("Claude", "Pro", [Window("5h", 40, resets_at=5000)], provider_id="claude",
                         fetched_at=100)
    failed = ProviderUsage("Claude", error="Network error", provider_id="claude")
    [r] = keep_last_good([good], [failed], now=1000)
    assert r.stale and r.error == "Network error"
    assert r.windows[0].used_percent == 40 and r.fetched_at == 100


def test_stale_window_that_has_reset_shows_zero():
    good = ProviderUsage("C", windows=[Window("5h", 90, resets_at=500)], provider_id="c")
    [r] = keep_last_good([good], [ProviderUsage("C", error="x", provider_id="c")], now=1000)
    assert r.windows[0].used_percent == 0


def test_success_replaces_stale_and_errors_without_history_pass_through():
    good = ProviderUsage("C", metrics=[Metric("Balance", "$1")], provider_id="c")
    fresh = ProviderUsage("C", metrics=[Metric("Balance", "$2")], provider_id="c")
    assert keep_last_good([good], [fresh]) == [fresh]
    err = ProviderUsage("D", error="nope", provider_id="d")
    assert keep_last_good([good], [err]) == [err]
