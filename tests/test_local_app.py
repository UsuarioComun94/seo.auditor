"""App local: servidor en 127.0.0.1, token, agregar sitio, auditar y PDF."""

import json
import os
import time
import urllib.error
import urllib.request

import pytest

from seo_auditor import __main__ as cli
from seo_auditor_app.local_app import start_server


def call(srv, token, path, body=None, host=None, tok=True):
    port = srv.server_address[1]
    headers = {"Host": host or f"127.0.0.1:{port}"}
    if tok:
        headers["X-Token"] = token
    data = json.dumps(body).encode() if body is not None else None
    if data:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


@pytest.fixture
def app(tmp_path):
    srv, token, ws = start_server(tmp_path / "SEO")
    yield srv, token, ws
    srv.shutdown()


def test_security_token_and_host(app):
    srv, token, _ = app
    code, body = call(srv, token, "/", tok=False)
    assert code == 200 and token.encode() in body
    assert call(srv, token, "/api/state", tok=False)[0] == 403                    # sin token
    assert call(srv, "otro", "/api/state")[0] == 403                              # token equivocado
    assert call(srv, token, "/api/state", host="evil.example")[0] == 403          # DNS rebinding
    assert call(srv, token, "/", host="evil.example", tok=False)[0] == 403


def test_add_site_validates_and_unknown_sites_404(app):
    srv, token, _ = app
    assert call(srv, token, "/api/site", {"nombre": "A", "dominio": "no-es-url", "modo": "own"})[0] == 400
    assert call(srv, token, "/api/site", {"nombre": "A", "dominio": "https://a.example/", "modo": "root"})[0] == 400
    assert call(srv, token, "/api/site", {"nombre": "C", "dominio": "https://c.example/", "modo": "client"})[0] == 400   # sin autorización
    assert call(srv, token, "/api/site", {"nombre": "A", "dominio": "https://a.example/", "modo": "own"})[0] == 200
    state = json.loads(call(srv, token, "/api/state")[1])
    assert [c["nombre"] for c in state["clientes"]] == ["A"]
    for bad in ("../../etc", "Nadie"):
        assert call(srv, token, "/api/site?name=" + bad)[0] == 404
        assert call(srv, token, "/api/pdf", {"name": bad})[0] == 404
        assert call(srv, token, "/api/audit", {"site": bad})[0] == 404


def test_audit_then_pdf_end_to_end(app, monkeypatch, fixture_server):
    srv, token, ws = app
    monkeypatch.setattr(cli, "is_public_host", lambda h: True)
    base = fixture_server.origin + "/seo.auditor/"
    assert call(srv, token, "/api/site", {"nombre": "Mi Sitio", "dominio": base, "modo": "own", "max_urls": "30"})[0] == 200
    assert call(srv, token, "/api/pdf", {"name": "Mi Sitio", "open": False})[0] == 400      # todavía sin auditar
    assert call(srv, token, "/api/audit", {"site": "Mi Sitio"})[0] == 200
    for _ in range(120):
        st = json.loads(call(srv, token, "/api/status")[1])
        if not st["running"]:
            break
        time.sleep(0.5)
    assert st["running"] is False and st["code"] == 0, st["log"]
    wb = json.loads(call(srv, token, "/api/site?name=Mi%20Sitio")[1])["wb"]
    assert wb["Resumen"]["rows"][0]["urls_rastreadas"] and wb["Issues"]["total"] > 0
    state = json.loads(call(srv, token, "/api/state")[1])
    assert state["comparativa"][0]["nombre"] == "Mi Sitio"
    code, body = call(srv, token, "/api/pdf", {"name": "Mi Sitio", "open": False})
    assert code == 200
    pdf = json.loads(body)["path"]
    assert open(pdf, "rb").read(5) == b"%PDF-"
    assert state["alertas"]["Mi Sitio"]["nivel"] == "primera"          # nombres con espacios también


def test_settings_schedule_psi_google_and_scheduled_run(app, monkeypatch, fixture_server, tmp_path):
    monkeypatch.setenv("PSI_API_KEY", "")
    from seo_auditor_app import local_app, scheduler
    srv, token, ws = app
    calls = []
    monkeypatch.setattr(scheduler, "install", lambda home, d, h, **k: calls.append(("on", d, h)) or "Cada lunes a las 09:00")
    monkeypatch.setattr(scheduler, "remove", lambda **k: calls.append(("off",)))
    assert call(srv, token, "/api/schedule", {"enabled": True, "day": 0, "hour": 9})[0] == 200
    aj = json.loads(call(srv, token, "/api/tasks")[1])["ajustes"]
    assert aj["programacion"]["enabled"] and aj["programacion"]["texto"].startswith("Cada lunes")
    assert call(srv, token, "/api/schedule", {"enabled": True, "day": "x", "hour": 9})[0] == 400
    assert call(srv, token, "/api/schedule", {"enabled": False})[0] == 200 and calls[-1] == ("off",)

    assert call(srv, token, "/api/settings", {"psi_key": "tiene espacio"})[0] == 400
    assert call(srv, token, "/api/settings", {"psi_key": "AIzaFAKEKEY"})[0] == 200
    assert (ws.root / "pagespeed.key").read_text() == "AIzaFAKEKEY"
    if os.name != "nt":                       # en Windows los permisos van por ACL del perfil, no por bits
        assert (ws.root / "pagespeed.key").stat().st_mode & 0o077 == 0
    assert call(srv, token, "/api/google/connect", {"client_id": ""})[0] == 400
    assert call(srv, token, "/api/google/disconnect", {})[0] == 200

    # corrida programada: audita todo, deja registro y alertas, y avisa
    monkeypatch.setattr(cli, "is_public_host", lambda h: True)
    monkeypatch.delenv("PSI_API_KEY", raising=False)
    notes = []
    monkeypatch.setattr(scheduler, "notify", lambda t, x, **k: notes.append((t, x)) or True)
    base = fixture_server.origin + "/seo.auditor/"
    assert call(srv, token, "/api/site", {"nombre": "Uno", "dominio": base, "modo": "own", "pagespeed": False})[0] == 200
    assert local_app.run_scheduled(ws) == 0 and local_app.run_scheduled(ws) == 0
    assert "===" in (ws.root / "registro.log").read_text() and notes
    state = json.loads(call(srv, token, "/api/state")[1])
    assert state["alertas"]["Uno"]["nivel"] in ("igual", "mejor", "atencion")


def _wait_job(srv, token, name, tries=100):
    import time
    for _ in range(tries):
        j = json.loads(call(srv, token, "/api/tasks")[1])
        if name in j["tareas"] and not j["tareas"][name]["running"]:
            return j
        time.sleep(0.05)
    raise AssertionError("la tarea no terminó")


def test_connections_test_psi_and_google(app, monkeypatch):
    from seo_auditor import pagespeed
    from seo_auditor.gsc_oauth import RestGscService, TokenStore
    srv, token, ws = app
    assert call(srv, token, "/api/connections/test", {"which": "otra"})[0] == 400
    # PageSpeed sin clave: falla con motivo legible y queda registrado
    assert call(srv, token, "/api/connections/test", {"which": "psi"})[0] == 200
    j = _wait_job(srv, token, "prueba psi")
    assert j["ajustes"]["conexiones"]["psi"]["ok"] is False and "clave" in j["ajustes"]["conexiones"]["psi"]["msg"]
    # con clave y respuesta correcta
    seen = []
    monkeypatch.setattr(pagespeed.PsiClient, "lab", lambda self, url, strategy="mobile": seen.append(self.key) or {})
    assert call(srv, token, "/api/settings", {"psi_key": "AIzaFAKEKEY"})[0] == 200
    assert call(srv, token, "/api/connections/test", {"which": "psi"})[0] == 200
    j = _wait_job(srv, token, "prueba psi")
    assert j["ajustes"]["conexiones"]["psi"]["ok"] is True and seen == ["AIzaFAKEKEY"]
    assert "AIzaFAKEKEY" not in json.dumps(j)                       # la clave nunca vuelve a la interfaz
    # cambiar o quitar la clave borra el resultado viejo
    assert call(srv, token, "/api/settings", {"psi_key": ""})[0] == 200
    assert "psi" not in json.loads(call(srv, token, "/api/tasks")[1])["ajustes"]["conexiones"]
    # Google: sin conectar -> error legible; conectado -> lista de propiedades
    assert call(srv, token, "/api/connections/test", {"which": "google"})[0] == 200
    j = _wait_job(srv, token, "prueba google")
    assert j["ajustes"]["conexiones"]["google"]["ok"] is False and "no está conectado" in j["ajustes"]["conexiones"]["google"]["msg"]
    TokenStore(ws.root).save("cid", "SECRETO", "REFRESH-TOKEN-X")
    monkeypatch.setattr(RestGscService, "list_sites", lambda self: ["sc-domain:a.com", "https://b.com/"])
    assert call(srv, token, "/api/connections/test", {"which": "google"})[0] == 200
    j = _wait_job(srv, token, "prueba google")
    g = j["ajustes"]["conexiones"]["google"]
    assert g["ok"] and "sc-domain:a.com" in g["msg"] and "REFRESH-TOKEN-X" not in json.dumps(j) and "SECRETO" not in json.dumps(j)
    assert call(srv, token, "/api/google/disconnect", {})[0] == 200
    assert "google" not in json.loads(call(srv, token, "/api/tasks")[1])["ajustes"]["conexiones"]


def test_connections_test_bing(app, monkeypatch):
    from seo_auditor import bing
    srv, token, ws = app
    assert call(srv, token, "/api/connections/test", {"which": "bing"})[0] == 200
    j = _wait_job(srv, token, "prueba bing")
    assert j["ajustes"]["conexiones"]["bing"]["ok"] is False and "clave" in j["ajustes"]["conexiones"]["bing"]["msg"]
    assert call(srv, token, "/api/settings", {"bing_key": "con espacio"})[0] == 400
    assert call(srv, token, "/api/settings", {"bing_key": None})[0] == 200 and not (ws.root / "bing.key").exists()
    monkeypatch.setattr(bing.BingClient, "sites", lambda self: [{"url": "https://a.com/", "verificado": True}] if self.key == "KEYBING" else [])
    assert call(srv, token, "/api/settings", {"bing_key": "KEYBING"})[0] == 200
    assert (ws.root / "bing.key").read_text() == "KEYBING"
    if os.name == "posix":
        assert (ws.root / "bing.key").stat().st_mode & 0o077 == 0
    assert call(srv, token, "/api/connections/test", {"which": "bing"})[0] == 200
    j = _wait_job(srv, token, "prueba bing")
    assert j["ajustes"]["conexiones"]["bing"]["ok"] and "https://a.com/" in j["ajustes"]["conexiones"]["bing"]["msg"]
    assert j["ajustes"]["bing"] is True and "KEYBING" not in json.dumps(j)
    assert call(srv, token, "/api/settings", {"bing_key": ""})[0] == 200
    st = json.loads(call(srv, token, "/api/tasks")[1])["ajustes"]
    assert "bing" not in st["conexiones"] and st["bing"] is False


def test_conexiones_file_concurrent_read_write_never_raises(tmp_path):
    import threading
    from seo_auditor.local import LocalWorkspace
    from seo_auditor_app import local_app
    ws = LocalWorkspace(tmp_path / "SEO")
    ws.init()
    errors = []

    def writer():
        for i in range(150):
            try:
                local_app._update_conexiones(ws, lambda d, i=i: d.__setitem__("psi", {"ok": True, "msg": str(i), "fecha": "x"}))
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

    def reader():
        for _ in range(300):
            try:
                assert isinstance(local_app._conexiones(ws), dict)
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
    ts = [threading.Thread(target=writer)] + [threading.Thread(target=reader) for _ in range(3)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errors
    (ws.root / "conexiones.json").write_text("{roto", encoding="utf-8")
    assert local_app._conexiones(ws) == {}                      # archivo dañado: el panel sigue andando
