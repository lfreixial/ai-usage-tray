"""Provider registry.

Adding a provider = adding one file to this folder:

    from ..models import Metric, Window
    from ..util import ProviderError, get_json
    from . import register
    from .base import Provider

    @register
    class MyProvider(Provider):
        id = "myprovider"          # config section: [providers.myprovider]
        name = "My Provider"

        def is_configured(self):
            return bool(self.config.get("api_key"))

        def fetch(self):
            data = get_json("https://...", {"Authorization": f"Bearer {self.config['api_key']}"})
            return self.result(metrics=[Metric("Balance", f"${data['balance']:.2f}")])

Every module in this package is imported automatically; nothing else needs editing.
"""
from __future__ import annotations

import importlib
import pkgutil
import traceback

from ..models import ProviderUsage
from ..util import ProviderError
from .base import Provider

REGISTRY: dict[str, type[Provider]] = {}


def register(cls: type[Provider]) -> type[Provider]:
    if cls.id in REGISTRY and REGISTRY[cls.id] is not cls:
        raise ValueError(f"duplicate provider id {cls.id!r}")
    REGISTRY[cls.id] = cls
    return cls


def discover() -> dict[str, type[Provider]]:
    """Import every module in this package so their @register decorators run."""
    for mod in pkgutil.iter_modules(__path__):
        if mod.name != "base" and not mod.name.startswith("_"):
            importlib.import_module(f"{__name__}.{mod.name}")
    return dict(sorted(REGISTRY.items(), key=lambda kv: (kv[1].order, kv[0])))


def active_providers(cfg: dict) -> list[Provider]:
    """Providers to show: configured ones, minus `enabled = false`, plus `enabled = true`."""
    section = cfg.get("providers", {})
    out = []
    for pid, cls in discover().items():
        pcfg = section.get(pid, {})
        enabled = pcfg.get("enabled")
        if enabled is False:
            continue
        p = cls(pcfg)
        try:
            configured = p.is_configured()
        except Exception:
            configured = False
        if enabled is True or configured:
            out.append(p)
    return out


def safe_fetch(p: Provider) -> ProviderUsage:
    """fetch() that never raises: errors become a message in the popup."""
    try:
        r = p.fetch()
        r.provider_id = r.provider_id or p.id
        return r
    except ProviderError as e:
        return ProviderUsage(p.name, error=str(e), provider_id=p.id)
    except Exception as e:
        traceback.print_exc()
        return ProviderUsage(p.name, error=f"{type(e).__name__}: {e}", provider_id=p.id)
