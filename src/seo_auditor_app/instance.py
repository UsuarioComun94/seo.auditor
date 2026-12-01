"""Una sola instancia de la app por carpeta de trabajo.

La instancia en marcha deja `instancia.json` (puerto, token, versión, pid) en la carpeta "SEO Auditor".
Al abrir otra: si la que está corriendo es igual o más nueva, se la trae al frente y la nueva se cierra;
si es más vieja, se le pide cerrarse y la nueva toma su lugar. Si el archivo quedó de una corrida que ya
no existe (no responde), se ignora. Todo es local (127.0.0.1) y el pedido de cierre exige el token.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

FILE = "instancia.json"
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # localhost nunca por el proxy del sistema


def parse_version(v: str) -> tuple[int, ...]:
    v = (v or "").strip().lower().removeprefix("app-").removeprefix("v")
    parts = []
    for p in v.split("."):
        digits = "".join(ch for ch in p if ch.isdigit())
        if not digits:
            return ()
        parts.append(int(digits))
    return tuple(parts)


def path(home: Path) -> Path:
    return home / FILE


def write(home: Path, port: int, token: str, version: str) -> None:
    home.mkdir(parents=True, exist_ok=True)
    tmp = path(home).with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"pid": os.getpid(), "port": port, "token": token, "version": version}, fh)
    os.replace(tmp, path(home))


def clear(home: Path, port: int | None = None) -> None:
    """Borra el archivo, pero solo si sigue siendo el de esta instancia."""
    try:
        data = json.loads(path(home).read_text(encoding="utf-8"))
        if port is None or data.get("port") == port:
            path(home).unlink()
    except (OSError, ValueError):
        pass


def read(home: Path) -> dict | None:
    try:
        d = json.loads(path(home).read_text(encoding="utf-8"))
        return d if isinstance(d.get("port"), int) and isinstance(d.get("token"), str) else None
    except (OSError, ValueError, AttributeError):
        return None


def _call(info: dict, route: str, method: str = "GET", timeout: float = 2.0) -> dict | None:
    req = urllib.request.Request(
        f"http://127.0.0.1:{info['port']}{route}", method=method, data=b"{}" if method == "POST" else None,
        headers={"Host": f"127.0.0.1:{info['port']}", "X-Token": info["token"], "Content-Type": "application/json"})
    try:
        with _OPENER.open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            return {"error": json.loads(exc.read().decode("utf-8")).get("error", ""), "status": exc.code}
        except Exception:  # noqa: BLE001
            return {"error": "", "status": exc.code}
    except Exception:  # noqa: BLE001 - no responde: instancia muerta
        return None


def alive(info: dict) -> dict | None:
    """Respuesta de /api/ping si ahí corre seo-auditor, o None."""
    r = _call(info, "/api/ping")
    return r if isinstance(r, dict) and r.get("app") == "seo-auditor" else None


def negotiate(home: Path, my_version: str, wait: float = 8.0) -> str:
    """'free' (seguir y abrir), 'focused' (ya había una igual o más nueva: se la trajo al frente, salir)
    o 'busy' (la vieja está auditando y no se pudo reemplazar: salir)."""
    info = read(home)
    if not info:
        return "free"
    ping = alive(info)
    if not ping:
        clear(home)
        return "free"
    if parse_version(ping.get("version", "")) >= parse_version(my_version):
        _call(info, "/api/focus", "POST")
        return "focused"
    r = _call(info, "/api/quit", "POST")
    if r and r.get("status") == 409:
        _call(info, "/api/focus", "POST")
        return "busy"
    end = time.time() + wait
    while time.time() < end:
        if not alive(info):
            clear(home)
            return "free"
        time.sleep(0.2)
    return "busy"
