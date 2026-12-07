from datetime import date

from ai_usage_tray.spend import SpendTracker


def test_drops_count_as_spend_and_topups_are_ignored(tmp_path):
    t = SpendTracker("x", tmp_path / "s.json")
    d1, d2 = date(2026, 12, 6), date(2026, 12, 7)
    assert t.record("USD", 10.0, d1).today == 0  # first reading: nothing to compare
    assert t.record("USD", 9.0, d1).today == 1.0
    s = t.record("USD", 20.0, d1)  # top-up
    assert s.today == 1.0
    s = t.record("USD", 18.5, d2)
    assert s.today == 1.5
    assert s.this_month == 2.5
    assert s.since == "2026-12-06"


def test_months_and_currencies_are_separate(tmp_path):
    t = SpendTracker("x", tmp_path / "s.json")
    t.record("CNY", 100.0, date(2026, 11, 30))
    t.record("CNY", 90.0, date(2026, 11, 30))
    t.record("USD", 5.0, date(2026, 12, 1))
    s = t.record("CNY", 85.0, date(2026, 12, 1))
    assert s.this_month == 5.0
    assert t.record("USD", 5.0, date(2026, 12, 1)).this_month == 0


def test_survives_corrupt_state(tmp_path):
    p = tmp_path / "s.json"
    p.write_text("{not json")
    assert SpendTracker("x", p).record("USD", 1.0).today == 0
