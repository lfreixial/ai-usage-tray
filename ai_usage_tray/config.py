"""User config (config.toml) and app state locations.

Linux:   ~/.config/ai-usage-tray/config.toml        state: ~/.local/state/ai-usage-tray/
macOS:   ~/Library/Application Support/ai-usage-tray/config.toml (state alongside)
Windows: %APPDATA%\\ai-usage-tray\\config.toml       (state alongside)
"""
from __future__ import annotations

import os
import sys
import tomllib
from pathlib import Path

from . import APP_ID

EXAMPLE_CONFIG = """\
# AI Usage Tray configuration.
# Providers are shown automatically when they're set up (logged in / API key present).
# Set `enabled = false` to hide one, or `enabled = true` to always show it.

# refresh_seconds = 300

[ui]
# sort = "urgency"        # put the provider closest to a limit first (default: "fixed")

[alerts]
# Desktop notifications. Each fires once per limit window.
# enabled = true
# thresholds = [80, 95]   # notify when a limit's usage crosses these percentages
# on_reset = true         # notify when a limit you'd pushed past the first threshold resets

[providers.claude]
# enabled = true
# expanded = true         # show this provider's details by default

[providers.codex]
# enabled = true

[providers.copilot]
# Uses your GitHub CLI login (`gh auth login`) automatically. Alternatively:
# token = "gho_..."       # or the GITHUB_TOKEN environment variable
# gh_path = "/path/to/gh" # if `gh` isn't on the PATH when the app starts

[providers.deepseek]
# Prefer the DEEPSEEK_API_KEY environment variable; if you put the key here,
# keep this file private (chmod 600 on Linux/macOS).
# api_key = "sk-..."
# low_balance = 2.0       # notify when the balance drops below this (account currency)
"""


def config_dir() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / APP_ID
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_ID
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / APP_ID


def state_dir() -> Path:
    if sys.platform.startswith("linux"):
        base = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
        return base / APP_ID
    return config_dir() / "state"


def config_path() -> Path:
    return Path(os.environ.get("AI_USAGE_CONFIG", config_dir() / "config.toml"))


def load_config() -> dict:
    p = config_path()
    if not p.exists():
        return {}
    with p.open("rb") as f:
        return tomllib.load(f)


def ensure_config_file() -> Path:
    """Create a commented example config if none exists; return its path."""
    p = config_path()
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(EXAMPLE_CONFIG)
        if os.name == "posix":
            p.chmod(0o600)
    return p


def refresh_seconds(cfg: dict) -> int:
    value = os.environ.get("AI_USAGE_REFRESH") or cfg.get("refresh_seconds") or 300
    return max(60, int(value))
