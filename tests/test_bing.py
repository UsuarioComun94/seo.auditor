"""Cliente de Bing Webmaster: contra un servidor HTTP local que imita el formato documentado por Microsoft."""

import json
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from seo_auditor import bing
from seo_auditor.bing import BingClient, BingError
from seo_auditor.models import CrawlResult

TODAY = date(2026, 12, 3)


def ms(d: date) -> str:
    import calendar
    return f"/Date({calendar.timegm(d.timetuple()) * 1000}-0300)/"


SITES = [{"Url": "https://ejemplo.com/", "IsVerified": True}, {"Url": "https://otro.com/", "IsVerified": False}]
STATS = [
    {"Query": "comprar zapatillas", "Date": ms(date(2026, 11, 20)), "Impressions": 100, "Clicks": 2, "AvgImpressionPosition": 8},
    {"Query": "comprar zapatillas", "Date": ms(date(2026, 11, 27)), "Impressions": 100, "Clicks": 4, "AvgImpressionPosition": 6},
    {"Query": "vieja", "Date": ms(date(2026, 6, 1)), "Impressions": 900, "Clicks": 9, "AvgImpressionPosition": 3},
    {"Query": "qué es una zapatilla", "Date": ms(date(2026, 11, 25)), "Impressions": 30, "Clicks": 0, "AvgImpressionPosition": 20},
]


@pytest.fixture()
def server():
    seen = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            u = urlsplit(self.path)
            q = parse_qs(u.query)
            seen.append((u.path, q))
            if q.get("apikey") != ["buena"]:
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ErrorCode":3,"Message":"InvalidApiKey"}')
                return
            data = SITES if u.path.endswith("GetUserSites") else STATS
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"d": data}).encode())

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}/webmaster/api.svc/json", seen
    srv.shutdown()


def test_sites_lists_verified_flag(server):
    base, _ = server
    assert BingClient("buena", base_url=base).sites() == [
        {"url": "https://ejemplo.com/", "verificado": True}, {"url": "https://otro.com/", "verificado": False}]


def test_invalid_key_error_does_not_leak_the_key(server):
    base, _ = server
    with pytest.raises(BingError) as exc:
        BingClient("mala-SECRETA", base_url=base).sites()
    assert "la clave no es válida" in str(exc.value)
    assert "SECRETA" not in str(exc.value)


def test_unreachable_error_does_not_leak_the_key():
    with pytest.raises(BingError) as exc:
        BingClient("SECRETA", base_url="http://127.0.0.1:1/x", timeout=1).sites()
    assert "SECRETA" not in str(exc.value)


def test_fetch_aggregates_last_28_days_and_weights_position(server):
    base, seen = server
    out = bing.fetch(BingClient("buena", base_url=base), "https://www.ejemplo.com/", today=TODAY)
    assert out["site"] == "https://ejemplo.com/"
    qs = {q["key"]: q for q in out["queries"]}
    assert "vieja" not in qs                                  # fuera de la ventana
    z = qs["comprar zapatillas"]
    assert (z["clicks"], z["impressions"], z["position"], z["ctr"]) == (6, 200, 7.0, 0.03)
    assert any(q["siteUrl"] == ["https://ejemplo.com/"] for _, q in seen if "siteUrl" in q)


def test_fetch_refuses_unverified_site(server):
    base, _ = server
    with pytest.raises(BingError, match="no está verificado"):
        bing.fetch(BingClient("buena", base_url=base), "https://otro.com", today=TODAY)


def test_empty_key_is_an_error():
    with pytest.raises(BingError):
        BingClient("  ").sites()


def test_keywords_classify_bing_queries():
    from seo_auditor import keywords
    r = CrawlResult(domain="https://ejemplo.com", name="Ejemplo", mode="own")
    r.bing = {"start": "2026-11-05", "end": "2026-12-03", "queries": [
        {"key": "comprar zapatillas", "clicks": 6, "impressions": 200, "ctr": 0.03, "position": 7.0},
        {"key": "ejemplo", "clicks": 50, "impressions": 60, "ctr": 0.8, "position": 1.0}]}
    rows = keywords.analyze_bing(r)
    assert rows[0]["consulta"] == "comprar zapatillas" and rows[0]["intencion"] == "transaccional"
    assert rows[0]["hallazgo"] == "oportunidad"
    assert rows[1]["hallazgo"] == "marca"
    tab = keywords.tab_rows(r, ["tipo", "consulta", "intencion", "hallazgo", "periodo"])
    assert ["consulta_bing", "comprar zapatillas", "transaccional", "oportunidad", "2026-11-05 a 2026-12-03"] in tab


def test_fetch_skips_malformed_rows_instead_of_failing(server, monkeypatch):
    base, _ = server
    bad = [{"Query": "mala fecha", "Date": "/Date(99999999999999999999)/", "Impressions": 5},
           {"Query": "mal número", "Date": ms(date(2026, 11, 25)), "Impressions": "x"},
           "no soy un dict", None,
           {"Query": "buena", "Date": ms(date(2026, 11, 25)), "Impressions": "10", "Clicks": "1", "AvgImpressionPosition": "4.5"}]
    monkeypatch.setattr(BingClient, "query_stats", lambda self, site: bad)
    out = bing.fetch(BingClient("buena", base_url=base), "https://ejemplo.com", today=TODAY)
    assert [q["key"] for q in out["queries"]] == ["buena"] and out["queries"][0]["position"] == 4.5
