"""Programar la auditoría semanal con el planificador del propio sistema (sin servicios nuestros).

Windows: tarea programada del usuario (schtasks). macOS: LaunchAgent. Linux: crontab.
Solo corre si la computadora está prendida a esa hora; no hace falta que la app esté abierta.
"""

from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from pathlib import Path

TASK = "SEO Auditor semanal"
LABEL = "com.seoauditor.semanal"
CRON_TAG = "# seo-auditor-semanal"
DAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]   # 0 = lunes
WIN_DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]


class ScheduleError(RuntimeError):
    pass


def _validate(day: int, hour: int) -> None:
    if not (isinstance(day, int) and 0 <= day <= 6 and isinstance(hour, int) and 0 <= hour <= 23):
        raise ScheduleError("día (0 a 6) u hora (0 a 23) fuera de rango")


def command(home: Path) -> list[str]:
    """Cómo se lanza la auditoría sin ventana: el ejecutable instalado, o python -m en desarrollo."""
    head = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "seo_auditor_app"]
    return head + ["--run-scheduled", "--home", str(home)]


def _run(args: list[str], runner=subprocess.run):
    return runner(args, capture_output=True, text=True, timeout=30)


def _win_quote(parts: list[str]) -> str:
    return " ".join('"' + p.replace('"', "") + '"' for p in parts)


def install(home: Path, day: int, hour: int, platform: str | None = None, runner=subprocess.run,
            user_home: Path | None = None) -> str:
    _validate(day, hour)
    platform = platform or sys.platform
    cmd = command(home)
    if platform.startswith("win"):
        r = _run(["schtasks", "/Create", "/TN", TASK, "/TR", _win_quote(cmd), "/SC", "WEEKLY", "/D", WIN_DAYS[day],
                  "/ST", f"{hour:02d}:00", "/F"], runner)
        if r.returncode:
            raise ScheduleError((r.stderr or r.stdout or "schtasks falló").strip()[:300])
    elif platform == "darwin":
        agents = (user_home or Path.home()) / "Library" / "LaunchAgents"
        agents.mkdir(parents=True, exist_ok=True)
        path = agents / f"{LABEL}.plist"
        plist = {"Label": LABEL, "ProgramArguments": cmd, "RunAtLoad": False,
                 "StartCalendarInterval": {"Weekday": (day + 1) % 7, "Hour": hour, "Minute": 0},   # launchd: 0 = domingo
                 "StandardOutPath": str(home / "registro.log"), "StandardErrorPath": str(home / "registro.log")}
        path.write_bytes(plistlib.dumps(plist))
        uid = str(os.getuid()) if hasattr(os, "getuid") else "501"
        _run(["launchctl", "bootout", f"gui/{uid}/{LABEL}"], runner)          # si ya estaba, se reemplaza
        r = _run(["launchctl", "bootstrap", f"gui/{uid}", str(path)], runner)
        if r.returncode:
            raise ScheduleError((r.stderr or r.stdout or "launchctl falló").strip()[:300])
    else:
        cur = _run(["crontab", "-l"], runner)
        lines = [ln for ln in (cur.stdout if cur.returncode == 0 else "").splitlines() if CRON_TAG not in ln]
        quoted = " ".join("'" + p.replace("'", "'\\''") + "'" for p in cmd)
        lines.append(f"0 {hour} * * {(day + 1) % 7} {quoted} {CRON_TAG}")
        r = runner(["crontab", "-"], input="\n".join(lines) + "\n", capture_output=True, text=True, timeout=30)
        if r.returncode:
            raise ScheduleError((r.stderr or "crontab falló").strip()[:300])
    return f"Cada {DAYS[day]} a las {hour:02d}:00"


def remove(platform: str | None = None, runner=subprocess.run, user_home: Path | None = None) -> None:
    platform = platform or sys.platform
    if platform.startswith("win"):
        _run(["schtasks", "/Delete", "/TN", TASK, "/F"], runner)
    elif platform == "darwin":
        uid = str(os.getuid()) if hasattr(os, "getuid") else "501"
        _run(["launchctl", "bootout", f"gui/{uid}/{LABEL}"], runner)
        path = (user_home or Path.home()) / "Library" / "LaunchAgents" / f"{LABEL}.plist"
        path.unlink(missing_ok=True)
    else:
        cur = _run(["crontab", "-l"], runner)
        if cur.returncode == 0:
            lines = [ln for ln in cur.stdout.splitlines() if CRON_TAG not in ln]
            runner(["crontab", "-"], input="\n".join(lines) + ("\n" if lines else ""), capture_output=True, text=True, timeout=30)


def notify(title: str, text: str, platform: str | None = None, runner=subprocess.run) -> bool:
    """Aviso del sistema, sin dependencias. Los textos viajan por variables de entorno (nunca dentro del comando)."""
    platform = platform or sys.platform
    env = {**os.environ, "SEO_TITLE": title[:80], "SEO_TEXT": text[:240]}
    try:
        if platform.startswith("win"):
            ps = ("Add-Type -AssemblyName System.Windows.Forms;Add-Type -AssemblyName System.Drawing;"
                  "$n=New-Object System.Windows.Forms.NotifyIcon;$n.Icon=[System.Drawing.SystemIcons]::Information;"
                  "$n.Visible=$true;$n.ShowBalloonTip(10000,$env:SEO_TITLE,$env:SEO_TEXT,"
                  "[System.Windows.Forms.ToolTipIcon]::None);Start-Sleep 11;$n.Dispose()")
            args = ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps]
        elif platform == "darwin":
            args = ["osascript", "-e", 'display notification (system attribute "SEO_TEXT") with title (system attribute "SEO_TITLE")']
        else:
            args = ["notify-send", title[:80], text[:240]]
        runner(args, env=env, capture_output=True, timeout=30)
        return True
    except Exception:  # noqa: BLE001 - un aviso nunca debe romper la corrida
        return False
