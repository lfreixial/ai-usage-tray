import pytest

from ai_usage_tray import providers
from ai_usage_tray.models import ProviderUsage
from ai_usage_tray.providers import active_providers, discover, safe_fetch
from ai_usage_tray.providers.base import Provider
from ai_usage_tray.providers.codex import window_label
from ai_usage_tray.util import ProviderError


def test_builtin_providers_are_discovered():
    assert {"claude", "codex", "deepseek"} <= set(discover())


def test_enable_disable_and_autodetect(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    ids = lambda cfg: {p.id for p in active_providers(cfg)}  # noqa: E731
    assert "deepseek" not in ids({})
    assert "deepseek" in ids({"providers": {"deepseek": {"api_key": "sk-test"}}})
    assert "deepseek" in ids({"providers": {"deepseek": {"enabled": True}}})
    assert "deepseek" not in ids({"providers": {"deepseek": {"api_key": "k", "enabled": False}}})


def test_safe_fetch_turns_errors_into_messages():
    class Boom(Provider):
        id, name = "boom", "Boom"

        def fetch(self):
            raise ProviderError("nope")

    r = safe_fetch(Boom())
    assert isinstance(r, ProviderUsage) and r.error == "nope" and r.name == "Boom"


def test_duplicate_ids_rejected():
    class A(Provider):
        id, name = "claude", "Fake"

    with pytest.raises(ValueError):
        providers.register(A)


@pytest.mark.parametrize("secs,label", [(18000, "5-hour"), (604800, "Weekly"), (86400, "1-day"), (None, "Limit")])
def test_codex_window_labels(secs, label):
    assert window_label(secs) == label


def test_deepseek_parses_balance_and_tracks_spend(monkeypatch, tmp_path):
    from ai_usage_tray.providers import deepseek

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setattr("ai_usage_tray.spend.state_dir", lambda: tmp_path)
    balances = iter(["12.50", "11.25"])
    monkeypatch.setattr(deepseek, "get_json", lambda *a, **k: {
        "is_available": True,
        "balance_infos": [{"currency": "USD", "total_balance": next(balances),
                           "granted_balance": "0.00", "topped_up_balance": "12.50"}]})
    p = deepseek.DeepSeek({"api_key": "sk-test"})
    p.fetch()
    r = p.fetch()
    assert r.metrics[0].value == "$11.25"
    assert r.metrics[1].value == "$1.25 today"
