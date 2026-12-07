import time

from ai_usage_tray.models import Metric, ProviderUsage, Window
from ai_usage_tray.summary import by_urgency, headline, short_name

H, WEEK = 3600, 7 * 86400


def sub(name, windows=(), metrics=(), **kw):
    return ProviderUsage(name, windows=list(windows), metrics=list(metrics), provider_id=name, **kw)


def test_short_names():
    assert short_name(Window("5-hour session", 0, None, 5 * H)) == "5h"
    assert short_name(Window("Weekly (all models)", 0, None, WEEK)) == "weekly"
    assert short_name(Window("Premium", 0, None, 31 * 86400)) == "monthly"
    assert short_name(Window("Custom", 0)) == "Custom"


def test_single_window_headline():
    now = time.time()
    h = headline(sub("codex", [Window("Weekly", 60, now + 2 * 86400, WEEK)]))
    assert h.text == "40% left · weekly" and h.bars == [60] and not h.attention


def test_two_windows_are_both_shown():
    now = time.time()
    r = sub("claude", [Window("5-hour session", 24, now + H, 5 * H), Window("Weekly", 33, now + 2 * 86400, WEEK)])
    h = headline(r)
    assert h.text == "5h 76% · wk 67% left" and h.bars == [24, 33]


def test_many_windows_show_shortest_and_tightest():
    now = time.time()
    r = sub("claude", [Window("5-hour session", 10, now + H, 5 * H), Window("Weekly", 30, now + 2 * 86400, WEEK),
                       Window("Weekly (Opus)", 70, now + 2 * 86400, WEEK)])
    assert headline(r).bars == [10, 70]


def test_attention_when_high_or_running_out():
    now = time.time()
    assert headline(sub("a", [Window("w", 85, now + 6 * 86400, WEEK)])).attention
    # 50% used one hour into a 5h window -> will run out
    assert headline(sub("b", [Window("5h", 50, now + 4 * H, 5 * H)])).attention


def test_metric_and_error_headlines():
    h = headline(sub("copilot", metrics=[Metric("Premium requests", "Unlimited", short="397 credits used")]))
    assert h.text == "Unlimited · 397 credits used" and h.bars == [] and not h.attention
    assert headline(sub("ds", metrics=[Metric("Balance", "$1", warn=True)])).attention
    e = headline(ProviderUsage("x", error="Login expired"))
    assert e.text == "Login expired" and e.attention


def test_urgency_order():
    now = time.time()
    calm = sub("calm", [Window("w", 10, now + 6 * 86400, WEEK)])
    hot = sub("hot", [Window("w", 92, now + 6 * 86400, WEEK)])
    broke = sub("broke", metrics=[Metric("Balance", "$0", warn=True)])
    balance = sub("balance", metrics=[Metric("Balance", "$9")])
    assert [r.name for r in by_urgency([calm, balance, hot, broke])] == ["broke", "hot", "calm", "balance"]
