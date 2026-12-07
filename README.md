# AI Usage Tray

A small cross-platform tray app that shows how much of your **Claude**, **ChatGPT / Codex** and **GitHub Copilot** subscription limits you have left, plus when each one resets, and your **DeepSeek** API credit balance and spending.

![Popup screenshot](docs/screenshot.png)

- **Left-click** the icon to open the popup. Each provider shows on one line with its limits (or balance); **click a provider** to expand its full details: every limit, reset countdowns and warnings. The app remembers which ones you've expanded, and the list scrolls once it reaches 70% of the screen height, so it stays compact however many providers you add.
- **Right-click** the icon for a text summary, Refresh, *Start on login* and Quit. On macOS, clicking the icon opens this menu.
- The **icon** is a ring showing your *most-used* limit. It's green, then amber at 70% and red at 90%.
- **Pace warning:** if you're using a limit fast enough to run out before it resets, the popup tells you when, e.g. "At this pace you'll run out ~Wed 14:00".
- **Alerts:** a desktop notification when a limit passes 80% and 95%, when a limit you'd pushed hard resets, and when an API balance drops below a level you set.
- **Resilient:** if a refresh fails (network blip, provider outage), the last good numbers stay on screen, marked as stale.
- It refreshes every 5 minutes. Only providers you've set up are shown.

Works on **Linux** (KDE Plasma, GNOME with the AppIndicator extension, and other desktops with a tray), **Windows** and **macOS**.

## Providers

| Provider | Set up | Shows |
|---|---|---|
| Claude Pro / Max | Log in to [Claude Code](https://docs.claude.com/en/docs/claude-code): run `claude` | 5-hour session, weekly (and per-model weekly limits if your plan has them) |
| ChatGPT Plus / Pro | Log in to the [Codex CLI](https://github.com/openai/codex): `codex login` | Codex 5-hour and/or weekly windows, whichever your plan has |
| GitHub Copilot | Log in to the [GitHub CLI](https://cli.github.com/): `gh auth login` (or set `GITHUB_TOKEN`) | Premium requests used of your monthly allowance (or credits used, on unlimited plans) |
| DeepSeek API | Set `DEEPSEEK_API_KEY`, or add `api_key` to the config file | Credit balance, plus spent today / this month (see below) |

Claude, Codex and Copilot reuse the CLIs' existing logins, so there's nothing to configure. A provider appears automatically once it's set up. Run `ai-usage-tray --providers` to see which ones are active.

**DeepSeek spending:** DeepSeek's API only reports your *current* balance; there's no usage-history endpoint. The app records each balance reading locally and adds up the drops, ignoring top-ups. Spending is therefore counted from the day the app first sees your key. If you top up and spend between two refreshes, that spending is undercounted. Expired granted credit is counted as spending.

## Configuration

Optional. Open it from the tray menu (**Open config file**), or run `ai-usage-tray --config` to print its path; the file is created with commented examples if it doesn't exist yet.

```toml
# refresh_seconds = 300

[ui]
sort = "urgency"           # provider closest to a limit first (default: "fixed", the built-in order)

[alerts]
enabled = true
thresholds = [80, 95]      # notify when a limit's usage crosses these percentages
on_reset = true            # notify when a limit you'd pushed past the first threshold resets

[providers.claude]
expanded = true            # show this provider's details by default

[providers.codex]
enabled = false            # hide a provider you don't want

[providers.deepseek]
api_key = "sk-..."         # or use the DEEPSEEK_API_KEY environment variable
low_balance = 2.0          # notify when the balance drops below this
```

Each alert fires once per limit window. The app remembers which alerts it has shown, so restarting it doesn't repeat them.

The file lives at `~/.config/ai-usage-tray/config.toml` on Linux, `~/Library/Application Support/ai-usage-tray/config.toml` on macOS and `%APPDATA%\ai-usage-tray\config.toml` on Windows. Changes are picked up at the next refresh.

## Install

With [uv](https://docs.astral.sh/uv/) (recommended):

```sh
uv tool install git+https://github.com/lfreixial/ai-usage-tray
ai-usage-tray
```

Or with pipx: `pipx install git+https://github.com/lfreixial/ai-usage-tray`

From a clone:

```sh
git clone https://github.com/lfreixial/ai-usage-tray && cd ai-usage-tray
uv run ai-usage-tray
```

To start it automatically, tick **Start on login** in the right-click menu, or run `ai-usage-tray --autostart on`.

### Command line

```
ai-usage-tray                  start the tray app
ai-usage-tray --print          print current usage in the terminal and exit
ai-usage-tray --providers      list providers and whether each is active
ai-usage-tray --config         print (and create) the config file path
ai-usage-tray --autostart on   start on login (off to disable)
ai-usage-tray --version
```

The environment variable `AI_USAGE_REFRESH=<seconds>` overrides the refresh interval. The default is 300 and the minimum is 60.

## Privacy: what it reads and sends

- **Reads**
  - Claude Code's login: `~/.claude/.credentials.json` (or `$CLAUDE_CONFIG_DIR`). On macOS it reads the Keychain item `Claude Code-credentials` instead.
  - Codex's login: `~/.codex/auth.json` (or `$CODEX_HOME`).
  - Your GitHub login, from `gh auth token`, `GITHUB_TOKEN`, the config file, or the Copilot editor plugins' `github-copilot/apps.json`.
  - Your DeepSeek API key, from `DEEPSEEK_API_KEY` or the config file.
- **Sends** each credential only to that provider's own endpoint over HTTPS:
  - `https://api.anthropic.com/api/oauth/usage`
  - `https://chatgpt.com/backend-api/wham/usage`
  - `https://api.github.com/copilot_internal/user`
  - `https://api.deepseek.com/user/balance`
- **Stores** only DeepSeek balance readings (amounts and dates, no keys), which alerts it has already shown, and which providers you've expanded, in the app's state folder. That's `~/.local/state/ai-usage-tray/` on Linux, or a `state` folder next to the config file elsewhere.
- **Never** writes, copies, logs or sends your credentials anywhere else. There's no telemetry, no analytics and no third-party servers.
- **Never** refreshes or changes your tokens. When a login expires, it asks you to run `claude` or `codex` once, and those tools refresh it.
- On KDE Plasma it also makes two local D-Bus calls: one asks Plasma where the tray is, the other runs a one-line KWin script that reports the cursor position. Together they place the popup next to the icon.

The app is small and each provider is a single file in [`ai_usage_tray/providers/`](ai_usage_tray/providers/), so it's easy to check what each one sends.

## Caveats

- The Claude, Codex and Copilot usage endpoints are **undocumented**. The official CLIs and editor extensions use them internally, but they aren't public APIs, so they can change or break without notice.
- ChatGPT's chat website has no published usage meter, so the ChatGPT section shows the **Codex** limits of your ChatGPT plan.
- Linux tray icons don't report where they were clicked. On KDE the popup opens exactly above the icon. On other desktops it opens near the mouse pointer.

## Adding a provider

Each provider is one file in `ai_usage_tray/providers/`. Files there are discovered automatically, so nothing else needs editing:

```python
# ai_usage_tray/providers/example.py
import os

from ..models import Metric, Window
from ..util import fmt_money, get_json
from . import register
from .base import Provider


@register
class Example(Provider):
    id = "example"        # config section: [providers.example]
    name = "Example AI"   # shown in the popup
    order = 50            # position in the popup

    def api_key(self):
        return os.environ.get("EXAMPLE_API_KEY") or self.config.get("api_key")

    def is_configured(self):   # shown automatically when this is true
        return bool(self.api_key())

    def fetch(self):           # runs on a worker thread
        data = get_json("https://api.example.com/v1/usage",
                        {"Authorization": f"Bearer {self.api_key()}"},
                        login_hint="API key rejected")
        return self.result(
            plan="Pro",
            windows=[Window("Daily", used_percent=data["used_pct"], resets_at=data["reset_ts"],
                            window_seconds=86400)],
            metrics=[Metric("Credit", fmt_money(data["credit"], "USD"))],
        )
```

- **`Window`** is a rate limit shown as a progress bar with a reset countdown. Pass `window_seconds` (the window's length) to get the "run out" warning.
- **`Metric`** is a label/value row, such as a balance, with an optional detail line. Set `alert="message"` to send a notification, which is sent once until the alert clears. `short="..."` adds text to the provider's collapsed one-line summary.
- For prepaid-credit APIs with no spending history, `spend.SpendTracker` works out spending from balance readings. See [`deepseek.py`](ai_usage_tray/providers/deepseek.py).
- Raise `ProviderError("short message")` for expected problems; the message is shown in the popup.

Run the tests with `uv run pytest`.

## Disclaimer

This is an unofficial tool. It is not affiliated with, endorsed by or supported by Anthropic, OpenAI or DeepSeek. "Claude" is a trademark of Anthropic, "ChatGPT" and "Codex" are trademarks of OpenAI, and "DeepSeek" is a trademark of its respective owner.

## License

[MIT](LICENSE)
