import json
import threading
import urllib.request
from pathlib import Path

from seo_auditor.local import LocalWorkspace
from seo_auditor_app import instance, local_app


def _serve(tmp_path, ctl=None):
    srv, token, ws = local_app.start_server(tmp_path, ctl=ctl)
    port = srv.server_address[1]
    instance.write(ws.root, port, token, local_app.__version__)
    return srv, token, ws, port


def test_parse_version():
    assert instance.parse_version("app-v0.3.10") > instance.parse_version("0.3.9")
    assert instance.parse_version("v1.0.0") == (1, 0, 0) and instance.parse_version("x") == ()


def test_free_when_no_file_or_stale(tmp_path):
    assert instance.negotiate(tmp_path, "0.3.3") == "free"
    instance.write(tmp_path, 1, "t", "0.3.2")                       # nadie escucha en el puerto 1
    assert instance.negotiate(tmp_path, "0.3.3") == "free"
    assert instance.read(tmp_path) is None                          # el archivo viejo se limpió


def test_same_or_newer_running_gets_focus_and_newcomer_exits(tmp_path):
    hits = []
    srv, token, ws, port = _serve(tmp_path, ctl={"focus": lambda: hits.append(1)})
    try:
        assert instance.negotiate(tmp_path, local_app.__version__) == "focused"
        assert instance.negotiate(tmp_path, "0.0.1") == "focused"
        for _ in range(50):
            if hits:
                break
            threading.Event().wait(0.05)
        assert hits
    finally:
        srv.shutdown()


def test_older_running_is_asked_to_quit_and_replaced(tmp_path):
    quit_called = threading.Event()
    srv, token, ws, port = _serve(tmp_path)

    def quit_():
        srv.shutdown()
        srv.server_close()
        quit_called.set()
    srv.RequestHandlerClass = local_app.make_handler(ws, local_app.Runner(ws), token, port, ctl={"quit": quit_})
    assert instance.negotiate(tmp_path, "99.0.0", wait=5) == "free"
    assert quit_called.is_set()


def test_busy_old_instance_is_not_killed(tmp_path):
    srv, token, ws, port = _serve(tmp_path)
    runner = local_app.Runner(ws)
    runner.state["running"] = True
    srv.RequestHandlerClass = local_app.make_handler(ws, runner, token, port)
    try:
        assert instance.negotiate(tmp_path, "99.0.0", wait=1) == "busy"
    finally:
        srv.shutdown()


def test_quit_requires_token_and_host(tmp_path):
    srv, token, ws, port = _serve(tmp_path)
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/quit", method="POST", data=b"{}",
                                     headers={"Host": f"127.0.0.1:{port}"})
        try:
            urllib.request.urlopen(req, timeout=3)
            assert False
        except urllib.error.HTTPError as e:
            assert e.code == 403
        info = json.loads(instance.path(tmp_path).read_text())
        assert info["token"] == token
    finally:
        srv.shutdown()


def test_clear_only_removes_own_file(tmp_path):
    instance.write(tmp_path, 5000, "t", "1.0.0")
    instance.clear(tmp_path, 6000)
    assert instance.read(tmp_path)
    instance.clear(tmp_path, 5000)
    assert instance.read(tmp_path) is None


def test_ping_ignores_system_proxy(tmp_path, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")      # proxy inexistente: no debe usarse para localhost
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    srv, token, ws, port = _serve(tmp_path)
    try:
        assert instance.alive(instance.read(tmp_path))
    finally:
        srv.shutdown()
