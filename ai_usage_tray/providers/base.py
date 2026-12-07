"""Base class for usage providers. See providers/__init__.py for how to add one."""
from __future__ import annotations

from typing import ClassVar

from ..models import Metric, ProviderUsage, Window


class Provider:
    #: short id, also the config section name: [providers.<id>]
    id: ClassVar[str]
    #: display name in the popup
    name: ClassVar[str]
    #: position in the popup (lower first)
    order: ClassVar[int] = 100

    def __init__(self, config: dict | None = None):
        #: this provider's [providers.<id>] table from config.toml
        self.config = config or {}

    def is_configured(self) -> bool:
        """True if the user has set this provider up (logged in, API key present...).

        Unconfigured providers are hidden unless the config says `enabled = true`.
        """
        return True

    def fetch(self) -> ProviderUsage:
        """Return current usage. Runs on a worker thread; may block on the network.

        Raise util.ProviderError("short message") for expected failures (expired login,
        missing key); the message is shown in the popup. Other exceptions are shown too.
        """
        raise NotImplementedError

    # convenience for subclasses
    def result(self, plan: str = "", windows: list[Window] | None = None,
               metrics: list[Metric] | None = None) -> ProviderUsage:
        return ProviderUsage(self.name, plan, windows or [], metrics or [], provider_id=self.id)
