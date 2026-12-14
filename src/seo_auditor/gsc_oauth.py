"""Search Console con tu propia cuenta de Google (modo local), sin google-auth ni cuenta de servicio.

Flujo "aplicación de escritorio" de Google: se abre el navegador, vos aceptás, Google devuelve un código a un
puerto local (127.0.0.1) y se canjea por un token de actualización con PKCE. Solo se pide permiso de LECTURA
de Search Console. El token queda en un archivo de tu carpeta, legible solo por tu usuario.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlsplit

import requests

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API_URL = "https://www.googleapis.com/webmasters/v3"
INSPECT_URL = "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect"
SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"


class OAuthError(RuntimeError):
    pass


class _Resp:
    def __init__(self, status):
        self.status = status


class ApiError(Exception):
    """Imita lo justo de googleapiclient.errors.HttpError para que gsc.py informe el código."""

    def __init__(self, status: int):
        super().__init__(f"HTTP {status}")
        self.resp = _Resp(status)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def pkce_pair() -> tuple[str, str]:
    verifier = _b64(secrets.token_bytes(48))
    return verifier, _b64(hashlib.sha256(verifier.encode()).digest())


class TokenStore:
    def __init__(self, home: Path, filename: str = "google_oauth.json"):
        self.path = Path(home) / filename

    def load(self) -> dict | None:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            return d if d.get("refresh_token") and d.get("client_id") else None
        except (OSError, ValueError):
            return None

    def save(self, client_id: str, client_secret: str, refresh_token: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"client_id": client_id, "client_secret": client_secret, "refresh_token": refresh_token}, fh)
        os.replace(tmp, self.path)

    def delete(self) -> None:
        self.path.unlink(missing_ok=True)


def authorize(client_id: str, client_secret: str, open_url, timeout: float = 180.0,
              auth_url: str = AUTH_URL, token_url: str = TOKEN_URL, session=None, scope: str = SCOPE) -> str:
    """Corre el flujo completo y devuelve el refresh_token. open_url(url) abre el navegador."""
    if not client_id.strip():
        raise OAuthError("falta el ID de cliente")
    sess = session or requests
    verifier, challenge = pkce_pair()
    state = secrets.token_urlsafe(24)
    got: dict = {}
    done = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            q = parse_qs(urlsplit(self.path).query)
            if "code" in q or "error" in q:
                got.update({k: v[0] for k, v in q.items()})
                body = "<meta charset=utf-8><h3>Listo. Ya podés volver a la app de SEO Auditor.</h3>".encode()
                self.send_response(200)
                done.set()
            else:
                body, _ = b"", self.send_response(404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    redirect = f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        open_url(auth_url + "?" + urlencode({
            "client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": scope,
            "code_challenge": challenge, "code_challenge_method": "S256", "state": state,
            "access_type": "offline", "prompt": "consent"}))
        if not done.wait(timeout):
            raise OAuthError("se agotó el tiempo esperando que aceptes en el navegador")
    finally:
        srv.shutdown()
        srv.server_close()
    if "error" in got:
        raise OAuthError(f"Google rechazó el permiso ({got['error']})")
    if not secrets.compare_digest(got.get("state", ""), state):
        raise OAuthError("respuesta con estado inválido; se descartó por seguridad")
    data = {"client_id": client_id, "code": got["code"], "code_verifier": verifier, "grant_type": "authorization_code",
            "redirect_uri": redirect}
    if client_secret.strip():
        data["client_secret"] = client_secret.strip()
    r = sess.post(token_url, data=data, timeout=20)
    body = r.json() if r.content else {}
    if r.status_code != 200 or not body.get("refresh_token"):
        raise OAuthError(f"Google no entregó el permiso ({body.get('error', r.status_code)})")
    return body["refresh_token"]


class RestGscService:
    """Mismo contorno que el cliente de Google: svc.searchanalytics().query(siteUrl=, body=).execute()."""

    def __init__(self, store: TokenStore, session=None, token_url: str = TOKEN_URL, api_url: str = API_URL,
                 inspect_url: str = INSPECT_URL):
        self.store, self.sess, self.token_url, self.api = store, session or requests, token_url, api_url
        self.inspect_url = inspect_url
        self._tok, self._exp = "", 0.0

    def _access(self) -> str:
        if self._tok and time.time() < self._exp - 60:
            return self._tok
        creds = self.store.load()
        if not creds:
            raise OAuthError("Google no está conectado: conectalo en Ajustes")
        data = {"client_id": creds["client_id"], "refresh_token": creds["refresh_token"], "grant_type": "refresh_token"}
        if creds.get("client_secret"):
            data["client_secret"] = creds["client_secret"]
        r = self.sess.post(self.token_url, data=data, timeout=20)
        body = r.json() if r.content else {}
        if r.status_code != 200 or "access_token" not in body:
            raise OAuthError("La conexión con Google venció o fue revocada: volvé a conectarla en Ajustes")
        self._tok, self._exp = body["access_token"], time.time() + float(body.get("expires_in", 3000))
        return self._tok

    def list_sites(self) -> list[str]:
        """Propiedades de Search Console a las que tiene acceso la cuenta conectada."""
        r = self.sess.get(f"{self.api}/sites", headers={"Authorization": f"Bearer {self._access()}"}, timeout=30)
        if r.status_code != 200:
            raise ApiError(r.status_code)
        return [s["siteUrl"] for s in (r.json().get("siteEntry") or []) if s.get("siteUrl")]

    def searchanalytics(self):
        outer = self

        class _Q:
            def query(self, siteUrl, body):
                class _Call:
                    def execute(_s):
                        url = f"{outer.api}/sites/{quote(siteUrl, safe='')}/searchAnalytics/query"
                        r = outer.sess.post(url, json=body, headers={"Authorization": f"Bearer {outer._access()}"}, timeout=60)
                        if r.status_code != 200:
                            raise ApiError(r.status_code)
                        return r.json()
                return _Call()
        return _Q()

    def urlInspection(self):
        outer = self

        class _Index:
            def inspect(self, body):
                class _Call:
                    def execute(_s):
                        r = outer.sess.post(outer.inspect_url, json=body, headers={"Authorization": f"Bearer {outer._access()}"}, timeout=60)
                        if r.status_code != 200:
                            raise ApiError(r.status_code)
                        return r.json()
                return _Call()

        class _Root:
            def index(self):
                return _Index()
        return _Root()
