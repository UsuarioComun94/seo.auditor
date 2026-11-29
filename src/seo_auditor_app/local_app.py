"""App local: un servidor en 127.0.0.1 + el panel web, dentro de una ventana propia (o del navegador).

Todo corre en tu computadora: el rastreo, los datos (carpeta "SEO Auditor") y los PDF. No hace falta
GitHub ni Google. El servidor solo escucha en 127.0.0.1 y cada pedido lleva un token al azar, para que
ninguna otra página abierta en tu navegador pueda ordenarle cosas.
"""

from __future__ import annotations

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

from seo_auditor.local import CLIENTES_HEADER, LocalWorkspace, safe_name
from seo_auditor.panel import parse_clients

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
        from seo_auditor.__main__ import main
        buf = io.StringIO()
        code = 1
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                code = main(["--panel", "--local-dir", str(self.ws.root), "--site", site])
        except BaseException as exc:  # noqa: BLE001 - nunca dejar el estado colgado
            buf.write(f"\nERROR: {type(exc).__name__}: {exc}\n")
        with self.lock:
            self.state = {"running": False, "site": site, "log": buf.getvalue()[-6000:], "code": code}

    def snapshot(self) -> dict:
        with self.lock:
            return dict(self.state)


def make_handler(ws: LocalWorkspace, runner: Runner, token: str, port: int):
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
            if not self._guard(True):
                return
            if url.path == "/api/state":
                panel = ws.read_panel()
                return self._json(200, {
                    "clientes": _read_clientes(ws), "comparativa": _objs(panel.get("Comparativa", {})),
                    "benchmark": _objs(panel.get("Benchmark", {})), "run": runner.snapshot(), "root": str(ws.root)})
            if url.path == "/api/status":
                return self._json(200, runner.snapshot())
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

        def _save_site(self, d: dict) -> None:
            row = {c: "" for c in CLIENTES_HEADER}
            row.update({
                "nombre": str(d.get("nombre", "")).strip(), "dominio": str(d.get("dominio", "")).strip(),
                "modo": str(d.get("modo", "own")).strip().lower(), "activo": "TRUE" if d.get("activo", True) else "FALSE",
                "autorizado": "TRUE" if d.get("autorizado") else "", "render_js": "TRUE" if d.get("render_js") else "",
                "max_urls": str(d.get("max_urls", "") or ""), "notas": str(d.get("notas", ""))[:200]})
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


def _read_clientes(ws: LocalWorkspace) -> list[dict]:
    ws.init()
    with ws.clientes.open(newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    return [{k.strip().lower(): (v or "") for k, v in r.items() if k} for r in rows if any((v or "").strip() for v in r.values())]


def start_server(root: Path | None = None):
    ws = LocalWorkspace(root or default_root())
    ws.init()
    token = secrets.token_urlsafe(24)
    runner = Runner(ws)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    srv.RequestHandlerClass = make_handler(ws, runner, token, srv.server_address[1])
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, token, ws


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    srv, token, ws = start_server()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    if "--selftest" in argv:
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
        webview.create_window("SEO Auditor", url, width=1280, height=860, min_size=(900, 600))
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
