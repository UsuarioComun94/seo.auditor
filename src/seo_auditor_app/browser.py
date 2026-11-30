"""Navegador de renderizado para sitios que necesitan JavaScript.

Orden: (1) Chromium propio ya descargado en "SEO Auditor/navegador"; (2) Microsoft Edge o Google Chrome que ya
estén instalados en la computadora (no se baja nada); (3) solo si no hay ninguno, se ofrece bajar Chromium
(unos 150 MB) una sola vez, desde Ajustes.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def folder(home: Path) -> Path:
    return home / "navegador"


def use_folder(home: Path) -> None:
    """Hace que el motor busque el navegador en la carpeta de la app (antes de importar playwright)."""
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(folder(home))


def installed(home: Path) -> bool:
    f = folder(home)
    return f.exists() and any(p.name.startswith("chromium") for p in f.iterdir())


def system_browser(env=None, platform: str | None = None, exists=os.path.exists) -> str:
    """Nombre del navegador del sistema que sirve para renderizar ('Microsoft Edge', 'Google Chrome') o ''."""
    env = os.environ if env is None else env
    platform = platform or sys.platform
    cands: list[tuple[str, str]] = []
    if platform.startswith("win"):
        for var in ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData"):
            base = env.get(var)
            if base:
                cands.append(("Microsoft Edge", os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe")))
                cands.append(("Google Chrome", os.path.join(base, "Google", "Chrome", "Application", "chrome.exe")))
    elif platform == "darwin":
        cands = [("Google Chrome", "/Applications/Google Chrome.app"), ("Microsoft Edge", "/Applications/Microsoft Edge.app")]
    else:
        cands = [("Google Chrome", "/usr/bin/google-chrome"), ("Microsoft Edge", "/usr/bin/microsoft-edge")]
    for name, path in cands:
        if exists(path):
            return name
    return ""


def available(home: Path, **kw) -> str:
    """Qué navegador usará el renderizado: 'Chromium propio', el del sistema, o '' si no hay ninguno."""
    if installed(home):
        return "Chromium propio"
    return system_browser(**kw)


def driver_command() -> list[str]:
    from playwright._impl._driver import compute_driver_executable
    exe = compute_driver_executable()
    return list(exe) if isinstance(exe, (tuple, list)) else [str(exe)]


def install(home: Path, runner=subprocess.run) -> tuple[bool, str]:
    use_folder(home)
    folder(home).mkdir(parents=True, exist_ok=True)
    extra = {"creationflags": 0x08000000} if os.name == "nt" else {}   # sin ventana de consola
    try:
        cmd = driver_command() + ["install", "chromium"]
        r = runner(cmd, capture_output=True, text=True, timeout=1800, env={**os.environ},
                   stdin=subprocess.DEVNULL, **extra)
    except Exception as exc:  # noqa: BLE001
        return False, f"No se pudo iniciar el instalador del navegador: {type(exc).__name__}"
    ok = r.returncode == 0 and installed(home)
    return ok, ("Navegador instalado." if ok else ((r.stderr or r.stdout or "falló la descarga").strip()[-300:]))
