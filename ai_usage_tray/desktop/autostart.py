"""Start-on-login support for Linux (XDG autostart), macOS (LaunchAgent) and Windows (Run key)."""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from .. import APP_ID


def _launch_command() -> list[str]:
    """Absolute command that starts this app (works for `uv tool install`, pip and `uv run`)."""
    exe = Path(sys.argv[0]).resolve()
    if exe.exists() and exe.suffix.lower() != ".py":
        if sys.platform == "win32":  # prefer the windowless launcher so no console pops up
            gui = exe.with_name("ai-usage-tray-gui.exe")
            if gui.exists():
                exe = gui
        return [str(exe)]
    found = shutil.which(APP_ID)
    if found:
        return [found]
    return [sys.executable, "-m", "ai_usage_tray"]


def _autostart_path() -> Path | None:
    if sys.platform.startswith("linux"):
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        return base / "autostart" / f"{APP_ID}.desktop"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "LaunchAgents" / "io.github.ai-usage-tray.plist"
    return None


def autostart_enabled() -> bool:
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
                winreg.QueryValueEx(k, APP_ID)
                return True
        except OSError:
            return False
    p = _autostart_path()
    return bool(p and p.exists())


def set_autostart(enabled: bool) -> None:
    cmd = _launch_command()
    if sys.platform == "win32":
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                            0, winreg.KEY_SET_VALUE) as k:
            if enabled:
                winreg.SetValueEx(k, APP_ID, 0, winreg.REG_SZ, subprocess.list2cmdline(cmd))
            else:
                try:
                    winreg.DeleteValue(k, APP_ID)
                except FileNotFoundError:
                    pass
        return
    p = _autostart_path()
    if p is None:
        raise RuntimeError("Start on login is not supported on this platform")
    if not enabled:
        p.unlink(missing_ok=True)
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "darwin":
        args = "".join(f"<string>{a}</string>" for a in cmd)
        p.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>io.github.ai-usage-tray</string>
<key>ProgramArguments</key><array>{args}</array>
<key>RunAtLoad</key><true/>
</dict></plist>
""")
    else:
        p.write_text(f"""[Desktop Entry]
Type=Application
Name=AI Usage Tray
Comment=Claude and ChatGPT/Codex usage limits in the tray
Exec={shlex.join(cmd)}
Icon=utilities-system-monitor
Terminal=false
X-GNOME-Autostart-enabled=true
""")

