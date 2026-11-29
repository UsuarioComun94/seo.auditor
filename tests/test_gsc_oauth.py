import base64
import hashlib
import json
import os
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from seo_auditor import gsc as gsc_mod
from seo_auditor.gsc_oauth import ApiError, OAuthError, RestGscService, TokenStore, authorize, pkce_pair


class FakeGoogle:
    """Servidor local que hace de token endpoint y de API de Search Console."""

    def __init__(self):
        self.posts, self.api_status = [], 200

        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n).decode()
                ctype = self.headers.get("Content-Type", "")
                data = json.loads(raw) if "json" in ctype else {k: v[0] for k, v in parse_qs(raw).items()}
                outer.posts.append((self.path, data, self.headers.get("Authorization")))
                if self.path == "/token":
                    if data.get("grant_type") == "refresh_token" and data["refresh_token"] != "R1":
                        return self._j(400, {"error": "invalid_grant"})
                    return self._j(200, {"access_token": "A1", "expires_in": 3600, "refresh_token": "R1"})
                return self._j(outer.api_status, {"rows": [{"keys": ["/x"], "clicks": 3, "impressions": 90, "ctr": .03, "position": 4.2}]})

            def _j(self, code, obj):
                b = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"


@pytest.fixture
def google():
    g = FakeGoogle()
    yield g
    g.srv.shutdown()


def test_pkce_challenge_matches_verifier():
    v, c = pkce_pair()
    assert c == base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode() and len(v) >= 43


def _browser(callback_extra):
    """Simula al usuario aceptando: abre la URL y vuelve al puerto local con el código."""
    def open_url(url):
        q = parse_qs(urlsplit(url).query)
        assert q["code_challenge_method"] == ["S256"] and q["scope"] == ["https://www.googleapis.com/auth/webmasters.readonly"]
        cb = q["redirect_uri"][0] + "/?" + callback_extra(q)
        threading.Thread(target=lambda: urllib.request.urlopen(cb, timeout=5).read(), daemon=True).start()
    return open_url


def test_authorize_exchanges_code_with_verifier(google):
    tok = authorize("cid", "sec", _browser(lambda q: f"code=C1&state={q['state'][0]}"), timeout=5,
                    token_url=google.base + "/token")
    assert tok == "R1"
    path, data, _ = google.posts[0]
    assert data["code"] == "C1" and data["client_secret"] == "sec" and len(data["code_verifier"]) >= 43
    assert data["redirect_uri"].startswith("http://127.0.0.1:")


def test_authorize_rejects_bad_state_denial_and_timeout(google):
    with pytest.raises(OAuthError, match="estado inválido"):
        authorize("cid", "", _browser(lambda q: "code=C1&state=otro"), timeout=5, token_url=google.base + "/token")
    assert google.posts == []                                           # nunca canjeó el código
    with pytest.raises(OAuthError, match="rechazó"):
        authorize("cid", "", _browser(lambda q: "error=access_denied"), timeout=5, token_url=google.base + "/token")
    with pytest.raises(OAuthError, match="agotó"):
        authorize("cid", "", lambda url: None, timeout=0.3, token_url=google.base + "/token")
    with pytest.raises(OAuthError, match="ID de cliente"):
        authorize(" ", "", lambda url: None)


def test_token_store_is_private(tmp_path):
    s = TokenStore(tmp_path)
    assert s.load() is None
    s.save("cid", "sec", "R1")
    assert s.load()["refresh_token"] == "R1"
    if os.name != "nt":
        assert (s.path.stat().st_mode & 0o077) == 0
    s.delete()
    assert s.load() is None


def test_service_refreshes_and_feeds_gsc_fetch(google, tmp_path):
    store = TokenStore(tmp_path)
    store.save("cid", "sec", "R1")
    svc = RestGscService(store, token_url=google.base + "/token", api_url=google.base + "/webmasters/v3")
    out = gsc_mod.fetch(svc, "sc-domain:ejemplo.com")
    assert out["pages"][0]["key"] == "/x" and out["queries"][0]["clicks"] == 3
    api_posts = [p for p in google.posts if p[0].startswith("/webmasters")]
    assert "sc-domain%3Aejemplo.com" in api_posts[0][0] and api_posts[0][2] == "Bearer A1"
    assert len([p for p in google.posts if p[0] == "/token"]) == 1      # el token se reutiliza


def test_service_errors_are_clear(google, tmp_path):
    store = TokenStore(tmp_path)
    with pytest.raises(OAuthError, match="no está conectado"):
        RestGscService(store, token_url=google.base + "/token").searchanalytics().query(siteUrl="x", body={}).execute()
    store.save("cid", "", "REVOCADO")
    with pytest.raises(OAuthError, match="venció o fue revocada"):
        RestGscService(store, token_url=google.base + "/token").searchanalytics().query(siteUrl="x", body={}).execute()
    store.save("cid", "", "R1")
    google.api_status = 403
    with pytest.raises(gsc_mod.GscError, match="403"):
        gsc_mod.fetch(RestGscService(store, token_url=google.base + "/token", api_url=google.base + "/webmasters/v3"), "p")
