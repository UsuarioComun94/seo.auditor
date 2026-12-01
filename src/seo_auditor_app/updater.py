"""Actualización desde GitHub Releases, sin instalar versiones nuevas a mano.

- Busca el Release `app-vX.Y.Z` más nuevo (API pública de GitHub, sin credenciales).
- Solo descarga de github.com/<repo>/releases/download/ y verifica el SHA-256 contra SHA256SUMS.txt del mismo
  Release (protege de descargas dañadas; no reemplaza una firma de código).
- Nunca actualiza sin que el usuario toque el botón.
- Windows: el .exe nuevo, ya descargado, espera a que el viejo se cierre, se copia sobre él y lo abre.
  macOS: lo mismo con el paquete .app. Los accesos directos y la tarea semanal siguen apuntando a la misma ruta.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from .instance import parse_version

REPO = "UsuarioComun94/seo.auditor"
API = f"https://api.github.com/repos/{REPO}/releases?per_page=30"
DOWNLOAD_PREFIX = f"https://github.com/{REPO}/releases/download/"
SUMS = "SHA256SUMS.txt"
TAG_RE = re.compile(r"^app-v\d+\.\d+\.\d+$")
MAX_BYTES = 400 * 1024 * 1024
FOLDER = "actualizacion"
RESULT = "resultado.json"
NO_AUTO = "sin-buscar-actualizaciones"


def asset_name(platform: str | None = None) -> str:
    return "seo-auditor-macos.zip" if (platform or sys.platform) == "darwin" else "seo-auditor-windows.zip"


def _get_json(url: str):
    import requests
    r = requests.get(url, timeout=15, headers={"Accept": "application/vnd.github+json", "User-Agent": "seo-auditor-app"})
    r.raise_for_status()
    return r.json()


def latest(current: str, releases: list[dict], platform: str | None = None) -> dict:
    """Decide si hay versión nueva. Devuelve {available, version, ...} y, si no se puede, 'motivo'."""
    want = asset_name(platform)
    best = None
    for rel in releases:
        tag = rel.get("tag_name", "")
        if rel.get("draft") or rel.get("prerelease") or not TAG_RE.match(tag):
            continue
        if best is None or parse_version(tag) > parse_version(best["tag_name"]):
            best = rel
    if best is None or parse_version(best["tag_name"]) <= parse_version(current):
        return {"available": False, "version": current}
    assets = {a.get("name"): a.get("browser_download_url", "") for a in best.get("assets", [])}
    out = {"available": True, "version": best["tag_name"].removeprefix("app-v"), "tag": best["tag_name"],
           "url": assets.get(want, ""), "sums_url": assets.get(SUMS, "")}
    if not out["url"] or not out["sums_url"]:
        out["available"] = False
        out["motivo"] = "El Release nuevo todavía no tiene los archivos completos."
    return out


def check(current: str, fetch=_get_json, platform: str | None = None) -> dict:
    try:
        return latest(current, fetch(API), platform)
    except Exception as exc:  # noqa: BLE001 - sin internet o límite de GitHub: no es un error de la app
        return {"available": False, "version": current, "motivo": f"No se pudo consultar GitHub ({type(exc).__name__})."}


def parse_sums(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(\S+)\s*$", line)
        if m:
            out[m.group(2)] = m.group(1).lower()
    return out


def _allowed(url: str) -> bool:
    return url.startswith(DOWNLOAD_PREFIX)


def download(url: str, sums_url: str, dest: Path, opener=None) -> Path:
    """Baja el zip y comprueba su SHA-256. Levanta ValueError si algo no cuadra."""
    import requests
    if not (_allowed(url) and _allowed(sums_url)):
        raise ValueError("La dirección de descarga no es la del repositorio oficial.")
    get = opener or (lambda u: requests.get(u, stream=True, timeout=60, headers={"User-Agent": "seo-auditor-app"}))
    r = get(sums_url)
    r.raise_for_status()
    expected = parse_sums(r.text if hasattr(r, "text") else r.content.decode("utf-8")).get(url.rsplit("/", 1)[-1])
    if not expected:
        raise ValueError("SHA256SUMS.txt no incluye el archivo a descargar.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    h, total = hashlib.sha256(), 0
    r = get(url)
    r.raise_for_status()
    with dest.open("wb") as fh:
        for chunk in r.iter_content(1 << 20):
            total += len(chunk)
            if total > MAX_BYTES:
                raise ValueError("La descarga es más grande de lo esperado.")
            h.update(chunk)
            fh.write(chunk)
    if h.hexdigest() != expected:
        dest.unlink(missing_ok=True)
        raise ValueError("La descarga no coincide con el SHA-256 publicado; se descartó.")
    return dest


def extract_exe(zip_path: Path, out_dir: Path, member: str = "seo-auditor.exe") -> Path:
    """Extrae solo el .exe esperado (sin rutas del zip: no hay path traversal)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if n == member]
        if not names:
            raise ValueError(f"El zip no contiene {member}.")
        info = z.getinfo(member)
        if info.file_size > MAX_BYTES:
            raise ValueError("El archivo extraído es más grande de lo esperado.")
        target = out_dir / "seo-auditor-nuevo.exe"
        with z.open(info) as src, target.open("wb") as dst:
            shutil.copyfileobj(src, dst)
    return target


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)     # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return code.value == 259                    # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def current_target(frozen: bool | None = None, executable: str | None = None, platform: str | None = None) -> Path | None:
    """Ruta que se reemplaza: el .exe (Windows) o el paquete .app (macOS). None si corre desde el código fuente."""
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    if not frozen:
        return None
    exe = Path(executable or sys.executable)
    if (platform or sys.platform) == "darwin":
        for p in exe.parents:
            if p.suffix == ".app":
                return p
        return None
    return exe


def prepare(home: Path, info: dict, platform: str | None = None, downloader=download) -> tuple[Path, Path]:
    """Descarga, verifica y deja listo el reemplazo. Devuelve (programa nuevo a lanzar, destino a reemplazar)."""
    target = current_target(platform=platform)
    if target is None:
        raise ValueError("Solo la app instalada se actualiza sola.")
    work = home / FOLDER
    shutil.rmtree(work, ignore_errors=True)
    zp = downloader(info["url"], info["sums_url"], work / asset_name(platform))
    if (platform or sys.platform) == "darwin":
        app = work / "seo-auditor.app"
        subprocess.run(["ditto", "-x", "-k", str(zp), str(work)], check=True, timeout=300)
        prog = app / "Contents" / "MacOS" / "seo-auditor"
        if not prog.exists():
            raise ValueError("El paquete descargado no tiene el formato esperado.")
        prog.chmod(0o755)
        return prog, target
    return extract_exe(zp, work), target


def _child_env() -> dict:
    """PyInstaller (onefile): un proceso hijo que es otra instancia del programa no debe heredar la carpeta temporal."""
    return {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}


def launch_replacer(prog: Path, target: Path, platform: str | None = None) -> None:
    args = [str(prog), "--finish-update", str(target), str(os.getpid())]
    if (platform or sys.platform) == "darwin":
        args.append(str(prog.parents[2]))
    kw = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "close_fds": True, "env": _child_env()}
    if os.name == "nt":
        kw["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000     # DETACHED | NEW_GROUP | NO_WINDOW
    else:
        kw["start_new_session"] = True
    subprocess.Popen(args, **kw)


def _write_result(home: Path | None, ok: bool, msg: str) -> None:
    if home is None:
        return
    try:
        home.mkdir(parents=True, exist_ok=True)
        (home / RESULT).write_text(json.dumps({"ok": ok, "msg": msg, "fecha": time.strftime("%Y-%m-%d %H:%M")}), encoding="utf-8")
    except OSError:
        pass


def finish_update(target: str, old_pid: int, new_app: str | None = None, home: Path | None = None,
                  wait: float = 60.0, sleep=time.sleep, relaunch=True, platform: str | None = None) -> int:
    """Lo corre el programa NUEVO: espera que el viejo se cierre, se copia sobre él y lo reabre."""
    platform = platform or sys.platform
    target_p = Path(target)
    end = time.time() + wait
    while _pid_alive(old_pid) and time.time() < end:
        sleep(0.3)
    ok, msg = False, "No se pudo reemplazar la versión anterior."
    while time.time() < end and not ok:
        try:
            if platform == "darwin":
                bak = target_p.with_name(target_p.name + ".anterior")
                shutil.rmtree(bak, ignore_errors=True)
                os.replace(target_p, bak)
                try:
                    subprocess.run(["ditto", new_app, str(target_p)], check=True, timeout=300)
                except Exception:
                    shutil.rmtree(target_p, ignore_errors=True)
                    os.replace(bak, target_p)
                    raise
                shutil.rmtree(bak, ignore_errors=True)
            else:
                tmp = target_p.with_name(target_p.name + ".nuevo")
                shutil.copyfile(sys.executable, tmp)
                os.replace(tmp, target_p)            # Windows: falla mientras el .exe viejo siga abierto
            ok, msg = True, "App actualizada."
        except Exception as exc:  # noqa: BLE001
            msg = f"No se pudo reemplazar la versión anterior ({type(exc).__name__}). Instalala a mano una vez."
            sleep(0.5)
    _write_result(home, ok, msg)
    if relaunch and target_p.exists():
        try:
            if platform == "darwin":
                subprocess.Popen(["open", str(target_p)], env=_child_env())
            else:
                kw = {"creationflags": 0x00000008 | 0x00000200 | 0x08000000} if os.name == "nt" else {}
                subprocess.Popen([str(target_p)], stdin=subprocess.DEVNULL, close_fds=True, env=_child_env(), **kw)
        except OSError:
            pass
    return 0 if ok else 1
