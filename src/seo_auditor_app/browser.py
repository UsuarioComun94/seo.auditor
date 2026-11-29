"""Navegador de renderizado (Chromium) para sitios que necesitan JavaScript.

La app instalada no lo trae (pesa unos 150 MB): se baja una sola vez, desde el botón de Ajustes, a la carpeta
"SEO Auditor/navegador". Usa el instalador del propio paquete playwright, que ya viene dentro de la app.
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


def driver_command() -> list[str]:
    from playwright._impl._driver import compute_driver_executable
    exe = compute_driver_executable()
    return list(exe) if isinstance(exe, (tuple, list)) else [str(exe)]


def install(home: Path, runner=subprocess.run) -> tuple[bool, str]:
    use_folder(home)
    folder(home).mkdir(parents=True, exist_ok=True)
    try:
        cmd = driver_command() + ["install", "chromium"]
        r = runner(cmd, capture_output=True, text=True, timeout=1800, env={**os.environ})
    except Exception as exc:  # noqa: BLE001
        return False, f"No se pudo iniciar el instalador del navegador: {type(exc).__name__}"
    ok = r.returncode == 0 and installed(home)
    return ok, ("Navegador instalado." if ok else ((r.stderr or r.stdout or "falló la descarga").strip()[-300:]))
