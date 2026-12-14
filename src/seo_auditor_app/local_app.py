"""App local: un servidor en 127.0.0.1 + el panel web, dentro de una ventana propia (o del navegador).

Todo corre en tu computadora: el rastreo, los datos (carpeta "SEO Auditor") y los PDF. No hace falta
GitHub ni Google. El servidor solo escucha en 127.0.0.1 y cada pedido lleva un token al azar, para que
ninguna otra página abierta en tu navegador pueda ordenarle cosas.
"""

from __future__ import annotations

import atexit
import contextlib
import csv
import io
import json
import os
import secrets
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from seo_auditor.alerts import compare as compare_changes
from seo_auditor.local import CLIENTES_HEADER, LocalWorkspace, _read_json, _write_json, safe_name
from seo_auditor.panel import parse_clients

from . import __version__, browser, instance, scheduler, updater

WEB = Path(__file__).parent / "web"
MAX_BODY = 64 * 1024
MODES = ("own", "client", "competitor")


def default_root() -> Path:
    return Path(os.environ.get("SEO_AUDITOR_HOME") or (Path.home() / "SEO Auditor"))


def _objs(table: dict) -> list[dict]:
    cols = table.get("columns", [])
    return [dict(zip(cols, list(r) + [""] * (len(cols) - len(r)))) for r in table.get("rows", [])]


def book_for_web(book: dict) -> dict:
    return {name: {"rows": _objs(t), "total": len(t.get("rows", []))} for name, t in book.get("tabs", {}).items()}


ADS_KEYS = {"meta": ("meta_ads.key", "META_ADS_TOKEN"), "chatgpt": ("chatgpt_ads.key", "CHATGPT_ADS_KEY"),
            "tiktok": ("tiktok_ads.key", "TIKTOK_ADS_TOKEN")}   # credenciales de pauta (solo lectura)


def apply_env(ws: LocalWorkspace) -> None:
    """Variables que el motor lee: navegador de renderizado y clave de PageSpeed (guardada solo en tu carpeta)."""
    if browser.installed(ws.root):
        browser.use_folder(ws.root)
    key = ws.root / "pagespeed.key"
    if key.exists():
        os.environ["PSI_API_KEY"] = key.read_text(encoding="utf-8").strip()
    bkey = ws.root / "bing.key"
    if bkey.exists():
        os.environ["BING_API_KEY"] = bkey.read_text(encoding="utf-8").strip()
    else:
        os.environ.pop("BING_API_KEY", None)
    gads = _read_json(ws.root / "google_ads.json", {})
    for k, env in (("developer_token", "GOOGLE_ADS_DEVELOPER_TOKEN"), ("login_customer_id", "GOOGLE_ADS_LOGIN_CUSTOMER_ID")):
        if isinstance(gads, dict) and gads.get(k):
            os.environ[env] = str(gads[k])
        else:
            os.environ.pop(env, None)
    for fname, env in ADS_KEYS.values():
        akey = ws.root / fname
        if akey.exists():
            os.environ[env] = akey.read_text(encoding="utf-8").strip()
        else:
            os.environ.pop(env, None)


def update_alerts(ws: LocalWorkspace) -> dict:
    names = [c["nombre"] for c in _read_clientes(ws) if c.get("nombre")]
    out = {n: compare_changes(ws.read_book(n)) for n in names if (ws.book_path(n)).exists()}
    _write_json(ws.root / "alertas.json", out)
    return out


def audit(ws: LocalWorkspace, site: str, quiet: bool = False) -> int:
    from seo_auditor.__main__ import main
    apply_env(ws)
    argv = ["--panel", "--local-dir", str(ws.root), "--site", site] + (["--quiet"] if quiet else [])
    code = main(argv)
    update_alerts(ws)
    return code


class Jobs:
    """Tareas largas de Ajustes (bajar el navegador, conectar Google), una por nombre."""

    def __init__(self):
        self.lock, self.state = threading.Lock(), {}

    def start(self, name: str, fn) -> bool:
        with self.lock:
            if self.state.get(name, {}).get("running"):
                return False
            self.state[name] = {"running": True, "ok": None, "msg": ""}

        def run():
            try:
                ok, msg = fn()
            except BaseException as exc:  # noqa: BLE001
                ok, msg = False, str(exc) or type(exc).__name__
            with self.lock:
                self.state[name] = {"running": False, "ok": ok, "msg": msg}
        threading.Thread(target=run, daemon=True).start()
        return True

    def snapshot(self) -> dict:
        with self.lock:
            return {k: dict(v) for k, v in self.state.items()}


class Runner:
    """Una auditoría a la vez, en un hilo, con el registro a la vista."""

    def __init__(self, ws: LocalWorkspace):
        self.ws, self.lock = ws, threading.Lock()
        self.state = {"running": False, "site": "", "log": "", "code": None}

    def start(self, site: str) -> bool:
        with self.lock:
            if self.state["running"]:
                return False
            self.state = {"running": True, "site": site, "log": "", "code": None}
        threading.Thread(target=self._run, args=(site,), daemon=True).start()
        return True

    def _run(self, site: str) -> None:
        buf = io.StringIO()
        code = 1
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                code = audit(self.ws, site)
        except BaseException as exc:  # noqa: BLE001 - nunca dejar el estado colgado
            buf.write(f"\nERROR: {type(exc).__name__}: {exc}\n")
        with self.lock:
            self.state = {"running": False, "site": site, "log": buf.getvalue()[-6000:], "code": code}

    def snapshot(self) -> dict:
        with self.lock:
            return dict(self.state)


class Updates:
    """Estado de la búsqueda de versión nueva (una consulta a GitHub al abrir, o cuando el usuario la pide)."""

    def __init__(self, ws: LocalWorkspace):
        self.ws, self.lock = ws, threading.Lock()
        self.info = {"available": False, "version": __version__, "checked": False}

    def auto_enabled(self) -> bool:
        return not (self.ws.root / updater.NO_AUTO).exists()

    def check(self) -> dict:
        res = updater.check(__version__)
        res["checked"] = True
        with self.lock:
            self.info = res
        return res

    def start_background(self) -> None:
        if self.auto_enabled() and getattr(sys, "frozen", False):
            threading.Thread(target=self.check, daemon=True).start()

    def snapshot(self) -> dict:
        with self.lock:
            out = dict(self.info)
        out["auto"] = self.auto_enabled()
        out["instalada"] = updater.current_target() is not None
        out["version_actual"] = __version__
        res = self.ws.root / updater.RESULT
        out["ultima"] = _read_json(res, None)
        if out["ultima"] is not None:
            res.unlink(missing_ok=True)          # se muestra una sola vez
        return out


def make_handler(ws: LocalWorkspace, runner: Runner, token: str, port: int, jobs: Jobs | None = None,
                 updates: Updates | None = None, ctl: dict | None = None):
    jobs = jobs or Jobs()
    updates = updates or Updates(ws)
    ctl = ctl or {}
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class H(BaseHTTPRequestHandler):
        server_version = "seo-auditor"

        def log_message(self, *a):  # silencio
            pass

        def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text/") or "json" in ctype else ""))
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

        def _guard(self, need_token: bool) -> bool:
            if self.headers.get("Host", "") not in allowed_hosts:          # anti DNS-rebinding
                self._json(403, {"error": "host no permitido"})
                return False
            if need_token and not secrets.compare_digest(self.headers.get("X-Token", ""), token):
                self._json(403, {"error": "token inválido"})
                return False
            return True

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                raise ValueError("pedido demasiado grande")
            return json.loads(self.rfile.read(n) or b"{}")

        def _known(self, name: str) -> str | None:
            for row in _read_clientes(ws):
                if row.get("nombre", "").casefold() == str(name).casefold():
                    return row["nombre"]
            return None

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path == "/":
                if not self._guard(False):
                    return
                html = (WEB / "index.html").read_text(encoding="utf-8").replace("__TOKEN__", token)
                return self._send(200, html.encode("utf-8"), "text/html")
            if url.path == "/favicon.ico":                  # sin ícono: evita un 403 en la consola
                return self._send(204, b"", "image/x-icon")
            if url.path == "/api/ping":                      # sin token: solo dice qué app y versión es
                if not self._guard(False):
                    return
                return self._json(200, {"app": "seo-auditor", "version": __version__})
            if not self._guard(True):
                return
            if url.path == "/api/state":
                panel = ws.read_panel()
                return self._json(200, {
                    "clientes": _read_clientes(ws), "comparativa": _objs(panel.get("Comparativa", {})),
                    "benchmark": _objs(panel.get("Benchmark", {})), "run": runner.snapshot(), "root": str(ws.root),
                    "alertas": _read_json(ws.root / "alertas.json", {}), "ajustes": _settings(ws),
                    "version": __version__, "actualizacion": updates.snapshot()})
            if url.path == "/api/status":
                return self._json(200, runner.snapshot())
            if url.path == "/api/tasks":
                return self._json(200, {"tareas": jobs.snapshot(), "ajustes": _settings(ws)})
            if url.path == "/api/site":
                name = self._known((parse_qs(url.query).get("name") or [""])[0])
                if not name:
                    return self._json(404, {"error": "sitio desconocido"})
                return self._json(200, {"wb": book_for_web(ws.read_book(name))})
            self._json(404, {"error": "no existe"})

        def do_POST(self):
            if not self._guard(True):
                return
            path = urlsplit(self.path).path
            try:
                data = self._body()
            except (ValueError, json.JSONDecodeError) as exc:
                return self._json(400, {"error": str(exc)})
            if path == "/api/focus":
                if ctl.get("focus"):
                    threading.Thread(target=ctl["focus"], daemon=True).start()
                return self._json(200, {"ok": True})
            if path == "/api/quit":
                if runner.snapshot().get("running"):
                    return self._json(409, {"error": "Hay una auditoría en curso."})
                self._json(200, {"ok": True})
                threading.Timer(0.4, ctl.get("quit") or (lambda: None)).start()
                return
            if path == "/api/update/check":
                return self._json(200, updates.check())
            if path == "/api/update/apply":
                if runner.snapshot().get("running"):
                    return self._json(409, {"error": "Esperá a que termine la auditoría en curso."})
                info = updates.snapshot()
                if not info.get("available"):
                    return self._json(400, {"error": "No hay una versión nueva para instalar."})

                def apply():
                    prog, target = updater.prepare(ws.root, info)
                    updater.launch_replacer(prog, target)
                    threading.Timer(1.0, ctl.get("quit") or (lambda: None)).start()
                    return True, "Actualizando: la app se va a cerrar y a abrir sola."
                if not jobs.start("actualizacion", apply):
                    return self._json(409, {"error": "Ya se está actualizando."})
                return self._json(200, {"started": True})
            if path == "/api/audit":
                site = str(data.get("site", "all"))
                if site != "all":
                    site = self._known(site) or ""
                    if not site:
                        return self._json(404, {"error": "sitio desconocido"})
                if not runner.start(site):
                    return self._json(409, {"error": "Ya hay una auditoría en curso."})
                return self._json(200, {"started": True})
            if path == "/api/site":
                return self._save_site(data)
            if path == "/api/schedule":
                return self._schedule(data)
            if path == "/api/settings":
                return self._settings_save(data)
            if path == "/api/browser/install":
                if not jobs.start("navegador", lambda: browser.install(ws.root)):
                    return self._json(409, {"error": "Ya se está instalando."})
                return self._json(200, {"started": True})
            if path == "/api/browser/test":
                def probe():
                    from seo_auditor.render import Renderer
                    apply_env(ws)
                    return Renderer("seo-auditor-probe").probe()
                if not jobs.start("prueba del navegador", probe):
                    return self._json(409, {"error": "Ya se está probando."})
                return self._json(200, {"started": True})
            if path == "/api/google/connect":
                cid, sec = str(data.get("client_id", "")).strip(), str(data.get("client_secret", "")).strip()
                if not cid or len(cid) > 300 or len(sec) > 300:
                    return self._json(400, {"error": "Pegá el ID de cliente de Google."})

                def connect():
                    from seo_auditor.gsc_oauth import TokenStore, authorize
                    rt = authorize(cid, sec, webbrowser.open)
                    TokenStore(ws.root).save(cid, sec, rt)
                    _forget_test(ws, "google")
                    return True, "Google conectado."
                if not jobs.start("google", connect):
                    return self._json(409, {"error": "Ya hay una conexión en curso."})
                return self._json(200, {"started": True})
            if path == "/api/google_ads/connect":
                from seo_auditor.gsc_oauth import TokenStore
                base = TokenStore(ws.root).load() or {}
                cid = str(data.get("client_id", "")).strip() or base.get("client_id", "")
                sec = str(data.get("client_secret", "")).strip() or base.get("client_secret", "")
                if not cid or len(cid) > 300 or len(sec) > 300:
                    return self._json(400, {"error": "Conectá primero Google (Search Console) o pegá el ID de cliente de Google."})

                def connect_ads():
                    from seo_auditor import ads as ads_mod
                    from seo_auditor.gsc_oauth import authorize
                    rt = authorize(cid, sec, webbrowser.open, scope=ads_mod.ADS_SCOPE)
                    TokenStore(ws.root, "google_ads_oauth.json").save(cid, sec, rt)
                    _forget_test(ws, "google_ads")
                    return True, "Google Ads conectado."
                if not jobs.start("google ads", connect_ads):
                    return self._json(409, {"error": "Ya hay una conexión en curso."})
                return self._json(200, {"started": True})
            if path == "/api/google_ads/disconnect":
                from seo_auditor.gsc_oauth import TokenStore
                TokenStore(ws.root, "google_ads_oauth.json").delete()
                _forget_test(ws, "google_ads")
                return self._json(200, {"ok": True})
            if path == "/api/google/disconnect":
                from seo_auditor.gsc_oauth import TokenStore
                TokenStore(ws.root).delete()
                _forget_test(ws, "google")
                return self._json(200, {"ok": True})
            if path == "/api/connections/test":
                which = str(data.get("which", ""))
                if which not in ("psi", "google", "bing", "meta", "chatgpt", "tiktok", "google_ads"):
                    return self._json(400, {"error": "conexión desconocida"})
                apply_env(ws)
                if not jobs.start(f"prueba {which}", lambda: _test_connection(ws, which)):
                    return self._json(409, {"error": "Ya se está probando."})
                return self._json(200, {"started": True})
            if path == "/api/pdf":
                name = self._known(data.get("name", ""))
                if not name:
                    return self._json(404, {"error": "sitio desconocido"})
                from seo_auditor.pdfreport import build_pdf
                book = ws.read_book(name)
                if not book.get("tabs", {}).get("Resumen", {}).get("rows"):
                    return self._json(400, {"error": "Todavía no se auditó este sitio."})
                out = build_pdf(book, ws.reports_dir() / f"{safe_name(name)}.pdf", site=name, panel=ws.read_panel())
                if data.get("open", True):
                    with contextlib.suppress(Exception):
                        webbrowser.open(out.resolve().as_uri())
                return self._json(200, {"path": str(out)})
            self._json(404, {"error": "no existe"})

        def _schedule(self, d: dict) -> None:
            try:
                if d.get("enabled"):
                    day, hour = int(d.get("day", 0)), int(d.get("hour", 9))
                    text = scheduler.install(ws.root, day, hour)
                    _write_json(ws.root / "programacion.json", {"enabled": True, "day": day, "hour": hour, "texto": text})
                else:
                    scheduler.remove()
                    _write_json(ws.root / "programacion.json", {"enabled": False})
            except (scheduler.ScheduleError, ValueError, TypeError) as exc:
                return self._json(400, {"error": str(exc)})
            self._json(200, {"ok": True, "ajustes": _settings(ws)})

        def _settings_save(self, d: dict) -> None:
            if "update_check" in d:
                flag = ws.root / updater.NO_AUTO
                if d["update_check"]:
                    flag.unlink(missing_ok=True)
                else:
                    flag.write_text("1", encoding="utf-8")
            if "psi_key" in d:
                key = str(d["psi_key"]).strip()
                if len(key) > 200 or any(c.isspace() for c in key):
                    return self._json(400, {"error": "La clave de PageSpeed no parece válida."})
                path = ws.root / "pagespeed.key"
                if key:
                    tmp = path.with_suffix(".key.tmp")
                    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                    with os.fdopen(fd, "w", encoding="utf-8") as fh:
                        fh.write(key)
                    os.replace(tmp, path)             # escritura atómica; el archivo nuevo nace con permisos 0600
                else:
                    path.unlink(missing_ok=True)
                    os.environ.pop("PSI_API_KEY", None)
            if "psi_key" in d:
                _forget_test(ws, "psi")
            if "bing_key" in d:
                key = str(d["bing_key"] or "").strip()
                if len(key) > 200 or any(c.isspace() for c in key):
                    return self._json(400, {"error": "La clave de Bing no parece válida."})
                path = ws.root / "bing.key"
                if key:
                    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                    with os.fdopen(fd, "w", encoding="utf-8") as fh:
                        fh.write(key)
                else:
                    path.unlink(missing_ok=True)
                    os.environ.pop("BING_API_KEY", None)
                _forget_test(ws, "bing")
            if "google_ads_dev_token" in d or "google_ads_login_id" in d:
                gads = _read_json(ws.root / "google_ads.json", {})
                gads = gads if isinstance(gads, dict) else {}
                if "google_ads_dev_token" in d:
                    tok = str(d["google_ads_dev_token"] or "").strip()
                    if len(tok) > 100 or any(c.isspace() for c in tok):
                        return self._json(400, {"error": "El developer token no parece válido."})
                    gads["developer_token"] = tok
                if "google_ads_login_id" in d:
                    lid = str(d["google_ads_login_id"] or "").strip().replace("-", "")
                    if lid and not lid.isdigit():
                        return self._json(400, {"error": "El ID de la cuenta administradora debe ser un número (con o sin guiones)."})
                    gads["login_customer_id"] = lid
                _write_json(ws.root / "google_ads.json", {k: v for k, v in gads.items() if v})
                _forget_test(ws, "google_ads")
            for which, (fname, env) in ADS_KEYS.items():
                if f"{which}_ads_key" in d:
                    secret = str(d[f"{which}_ads_key"] or "").strip()
                    if len(secret) > 600 or any(c.isspace() for c in secret):
                        return self._json(400, {"error": "La credencial no parece válida (sin espacios, hasta 600 caracteres)."})
                    path = ws.root / fname
                    if secret:
                        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                        with os.fdopen(fd, "w", encoding="utf-8") as fh:
                            fh.write(secret)
                    else:
                        path.unlink(missing_ok=True)
                        os.environ.pop(env, None)
                    _forget_test(ws, which)
            self._json(200, {"ok": True, "ajustes": _settings(ws)})

        def _save_site(self, d: dict) -> None:
            row = {c: "" for c in CLIENTES_HEADER}
            row.update({
                "nombre": str(d.get("nombre", "")).strip(), "dominio": str(d.get("dominio", "")).strip(),
                "modo": str(d.get("modo", "own")).strip().lower(), "activo": "TRUE" if d.get("activo", True) else "FALSE",
                "autorizado": "TRUE" if d.get("autorizado") else "", "render_js": "TRUE" if d.get("render_js") else "",
                "max_urls": str(d.get("max_urls", "") or ""), "notas": str(d.get("notas", ""))[:200],
                "search_console": str(d.get("search_console", "")).strip()[:200],
                "pagespeed": "TRUE" if d.get("pagespeed", True) else "FALSE",
                "meta_ads": str(d.get("meta_ads", "")).strip().replace("act_", "")[:30],
                "chatgpt_ads": "TRUE" if d.get("chatgpt_ads") else "",
                "tiktok_ads": str(d.get("tiktok_ads", "")).strip()[:30], "google_ads": str(d.get("google_ads", "")).strip().replace("-", "")[:20]})
            if row["modo"] not in MODES:
                return self._json(400, {"error": "el modo debe ser own, client o competitor"})
            ents = parse_clients(CLIENTES_HEADER, [[row[c] for c in CLIENTES_HEADER]], require_sheet=False)
            if not ents or (row["activo"] == "TRUE" and ents[0].errors):
                return self._json(400, {"error": "; ".join(ents[0].errors) if ents else "datos incompletos"})
            rows = _read_clientes(ws)
            for i, r in enumerate(rows):
                if r.get("nombre", "").casefold() == row["nombre"].casefold():
                    rows[i] = row
                    break
            else:
                rows.append(row)
            ws.init()
            tmp = ws.clientes.with_suffix(".tmp")
            with tmp.open("w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(CLIENTES_HEADER)
                for r in rows:
                    w.writerow([r.get(c, "") for c in CLIENTES_HEADER])
            os.replace(tmp, ws.clientes)
            self._json(200, {"ok": True})

    return H


_CONN_LOCK = threading.Lock()   # la prueba escribe conexiones.json mientras el panel lo lee: en Windows eso daría PermissionError


def _conexiones(ws: LocalWorkspace) -> dict:
    with _CONN_LOCK:
        try:
            data = _read_json(ws.root / "conexiones.json", {})
        except Exception:  # noqa: BLE001 - un archivo roto nunca debe tumbar el panel
            return {}
        return data if isinstance(data, dict) else {}


def _update_conexiones(ws: LocalWorkspace, fn) -> None:
    with _CONN_LOCK:
        try:
            data = _read_json(ws.root / "conexiones.json", {})
        except Exception:  # noqa: BLE001
            data = {}
        data = data if isinstance(data, dict) else {}
        if fn(data) is not False:
            _write_json(ws.root / "conexiones.json", data)


def _forget_test(ws: LocalWorkspace, which: str) -> None:
    _update_conexiones(ws, lambda d: d.pop(which, None) is not None)


def _test_connection(ws: LocalWorkspace, which: str) -> tuple[bool, str]:
    """Prueba real contra Google. Guarda el resultado (sin secretos) para mostrarlo en Conexiones."""
    import datetime as dt
    try:
        if which == "psi":
            from seo_auditor.pagespeed import PsiClient
            key = (ws.root / "pagespeed.key").read_text(encoding="utf-8").strip() if (ws.root / "pagespeed.key").exists() else ""
            if not key:
                raise RuntimeError("No hay clave guardada.")
            PsiClient(key, timeout=90, retries=0).lab("https://example.com/")
            ok, msg = True, "La clave funciona: PageSpeed respondió."
        elif which == "google_ads":
            from seo_auditor import ads as ads_mod
            from seo_auditor.gsc_oauth import TokenStore
            store = TokenStore(ws.root, "google_ads_oauth.json")
            if store.load() is None:
                raise RuntimeError("Google Ads no está conectado.")
            gads = _read_json(ws.root / "google_ads.json", {})
            try:
                ids = ads_mod.GoogleAdsClient(ads_mod.OAuthAccess(store), (gads or {}).get("developer_token", ""),
                                              (gads or {}).get("login_customer_id", ""), timeout=30).accessible()
            except ads_mod.AdsError as exc:
                raise RuntimeError(str(exc)) from None
            ok = True
            msg = ("Conectado. Cuentas de Google Ads a las que llega: " + ", ".join(ids[:8]) + (" …" if len(ids) > 8 else "")
                   if ids else "Conectado, pero esta cuenta de Google no tiene acceso a cuentas de Google Ads.")
        elif which in ADS_KEYS:
            from seo_auditor import ads as ads_mod
            path = ws.root / ADS_KEYS[which][0]
            secret = path.read_text(encoding="utf-8").strip() if path.exists() else ""
            if not secret:
                raise RuntimeError("No hay credencial guardada.")
            try:
                if which == "tiktok":
                    adv = next((c.get("tiktok_ads", "") for c in _read_clientes(ws) if c.get("tiktok_ads")), "")
                    if not adv:
                        raise RuntimeError("Para probar, cargá el número de anunciante de TikTok en algún sitio (botón + Sitio).")
                    ads_mod.TikTokAdsClient(secret, timeout=30).advertisers_ping(adv)
                    msg = f"El token funciona: TikTok respondió para el anunciante {adv}."
                elif which == "meta":
                    accts = ads_mod.MetaAdsClient(secret, timeout=30).accounts()
                    shown = ", ".join(f"{a['name'] or 'sin nombre'} ({a['id']})" for a in accts[:6])
                    msg = ("Token válido. Cuentas publicitarias a las que llega: " + shown + (" …" if len(accts) > 6 else "")
                           if accts else "Token válido, pero no devuelve cuentas publicitarias: revisá que tenga el permiso ads_read y acceso a la cuenta.")
                else:
                    from datetime import date, timedelta
                    day = (date.today() - timedelta(days=1)).isoformat()
                    ads_mod.ChatGptAdsClient(secret, timeout=30).insights(day, day)
                    msg = "La clave funciona: ChatGPT Ads respondió."
                ok = True
            except ads_mod.AdsError as exc:
                raise RuntimeError(str(exc)) from None
        elif which == "bing":
            from seo_auditor.bing import BingClient
            path = ws.root / "bing.key"
            key = path.read_text(encoding="utf-8").strip() if path.exists() else ""
            if not key:
                raise RuntimeError("No hay clave guardada.")
            sites = BingClient(key, timeout=30).sites()
            ok = True
            ver = [x["url"] for x in sites if x["verificado"]]
            msg = ("Clave válida. Sitios verificados en Bing: " + ", ".join(ver[:8]) + (" …" if len(ver) > 8 else "")
                   if ver else "Clave válida, pero no tenés sitios verificados en Bing Webmaster Tools.")
        else:
            from seo_auditor.gsc_oauth import ApiError, OAuthError, RestGscService, TokenStore
            try:
                sites = RestGscService(TokenStore(ws.root)).list_sites()
            except ApiError as exc:
                raise RuntimeError(f"Search Console respondió {exc.resp.status}") from None
            except OAuthError as exc:
                raise RuntimeError(str(exc)) from None
            ok = True
            msg = ("Conectado. Propiedades a las que tenés acceso: " + ", ".join(sites[:8]) + (" …" if len(sites) > 8 else "")
                   if sites else "Conectado, pero esta cuenta de Google no tiene propiedades en Search Console.")
    except BaseException as exc:  # noqa: BLE001
        ok, msg = False, str(exc) or type(exc).__name__
    _update_conexiones(ws, lambda d: d.__setitem__(which, {"ok": ok, "msg": msg[:400],
                                                            "fecha": dt.datetime.now().strftime("%Y-%m-%d %H:%M")}))
    return ok, msg


def _settings(ws: LocalWorkspace) -> dict:
    from seo_auditor.gsc_oauth import TokenStore
    return {"programacion": _read_json(ws.root / "programacion.json", {"enabled": False}),
            "navegador": browser.installed(ws.root), "navegador_usado": browser.available(ws.root), "google": TokenStore(ws.root).load() is not None,
            "psi": (ws.root / "pagespeed.key").exists(), "bing": (ws.root / "bing.key").exists(),
            "meta": (ws.root / "meta_ads.key").exists(), "chatgpt": (ws.root / "chatgpt_ads.key").exists(),
            "tiktok": (ws.root / "tiktok_ads.key").exists(), "google_ads": (ws.root / "google_ads_oauth.json").exists(), "dias": scheduler.DAYS,
            "conexiones": _conexiones(ws)}


def _read_clientes(ws: LocalWorkspace) -> list[dict]:
    ws.init()
    with ws.clientes.open(newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    return [{k.strip().lower(): (v or "") for k, v in r.items() if k} for r in rows if any((v or "").strip() for v in r.values())]


def start_server(root: Path | None = None, ctl: dict | None = None):
    ws = LocalWorkspace(root or default_root())
    ws.init()
    token = secrets.token_urlsafe(24)
    runner = Runner(ws)
    apply_env(ws)
    updates = Updates(ws)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    srv.RequestHandlerClass = make_handler(ws, runner, token, srv.server_address[1], updates=updates, ctl=ctl)
    srv.updates = updates
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, token, ws


def run_scheduled(ws: LocalWorkspace) -> int:
    """Auditoría semanal sin ventana: audita todo, guarda el registro y avisa si algo empeoró."""
    ws.init()
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        code = audit(ws, "all", quiet=True)
    with (ws.root / "registro.log").open("a", encoding="utf-8") as fh:
        fh.write(f"\n=== {__import__('datetime').datetime.now():%Y-%m-%d %H:%M} (código {code}) ===\n{buf.getvalue()[-4000:]}")
    alerts = _read_json(ws.root / "alertas.json", {})
    bad = [f"{n}: {a['mensajes'][0]}" for n, a in alerts.items() if a.get("nivel") == "atencion"]
    if bad:
        scheduler.notify(f"SEO Auditor: {len(bad)} sitio(s) para revisar", " · ".join(bad))
    else:
        scheduler.notify("SEO Auditor", "Auditoría semanal lista: sin cambios importantes." if code == 0 else
                         "La auditoría semanal terminó con avisos; mirá el registro.")
    return code


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    root = None
    if "--home" in argv and argv.index("--home") + 1 < len(argv):
        root = Path(argv[argv.index("--home") + 1])
    if "--run-scheduled" in argv:
        ws = LocalWorkspace(root or default_root())
        return run_scheduled(ws)
    selftest = "--selftest" in argv
    if not selftest:
        state = instance.negotiate(root or default_root(), __version__)
        if state != "free":                  # ya hay una abierta (se la trajo al frente): no abrir otra
            return 0
    window = {}

    def focus():
        w = window.get("w")
        if w is not None:
            with contextlib.suppress(Exception):
                w.restore()
                w.show()

    def quit_app():
        with contextlib.suppress(Exception):
            instance.clear(root or default_root())
        os._exit(0)

    srv, token, ws = start_server(root, ctl={"focus": focus, "quit": quit_app})
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    if not selftest:
        instance.write(ws.root, srv.server_address[1], token, __version__)
        atexit.register(instance.clear, ws.root, srv.server_address[1])
        srv.updates.start_background()
    if selftest:
        import urllib.request
        req = urllib.request.Request(url, headers={"Host": f"127.0.0.1:{srv.server_address[1]}"})
        html = urllib.request.urlopen(req, timeout=10).read().decode()
        ok = "Panel SEO" in html and token in html
        lines = [f"{'OK' if ok else 'FALLA'}   panel local en {url} (carpeta {ws.root})"]
        try:
            from seo_auditor.pdfreport import build_pdf
            from seo_auditor.report import load_schema
            from seo_auditor.rules import load_rules
            load_rules(), load_schema()
            res = ["run_id", "fecha_utc", "dominio", "modo", "urls_rastreadas", "criticos", "altos", "medios", "bajos",
                   "puntaje", "delta_puntaje_vs_anterior", "plataforma"]
            book = {"tabs": {"Resumen": {"columns": res, "rows": [["r", "2026-01-01", "https://x.test/", "own", 1, 0, 0, 0, 0, 90, "", ""]]}}}
            pdf = build_pdf(book, ws.root / "selftest.pdf", site="x")
            lines.append(f"OK   reglas, esquema y PDF ({pdf.stat().st_size} bytes)")
            pdf.unlink()
        except Exception as exc:  # noqa: BLE001
            ok = False
            lines.append(f"FALLA reglas/esquema/PDF: {type(exc).__name__}: {exc}")
        try:
            from . import browser as _b
            cmd = _b.driver_command()
            lines.append("OK   instalador del navegador presente" if Path(cmd[0]).exists() else "AVISO falta el instalador del navegador")
        except Exception as exc:  # noqa: BLE001
            lines.append(f"AVISO instalador del navegador no disponible ({type(exc).__name__})")
        try:
            import webview  # noqa: F401
            lines.append("OK   pywebview presente")
        except Exception as exc:  # noqa: BLE001
            lines.append(f"AVISO sin pywebview ({type(exc).__name__}): se abrirá en el navegador")
        text = "\n".join(lines)
        out = os.environ.get("SEO_APP_SELFTEST_OUT")
        if out:
            Path(out).write_text(text + "\n", encoding="utf-8")
        if sys.stdout:
            print(text)
        return 0 if ok else 1
    try:
        import webview  # pywebview: ventana propia
        window["w"] = webview.create_window("SEO Auditor", url, width=1280, height=860, min_size=(900, 600))
        webview.start()
    except Exception:  # noqa: BLE001 - sin pywebview o sin motor web, se abre el navegador
        webbrowser.open(url)
        if sys.stdout:
            print(f"Panel abierto en {url}\nDejá esta ventana abierta; Ctrl+C para cerrar.")
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
