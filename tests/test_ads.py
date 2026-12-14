"""Conectores de pauta (solo lectura) con una sesión simulada, y acciones de pauta."""

import json
from datetime import date

import pytest
import requests

from seo_auditor import ads
from seo_auditor.actions import build_actions, pauta_rows, paid_changes, PAUTA_COLUMNS
from seo_auditor.models import CrawlResult


class Resp:
    def __init__(self, status=200, body=None):
        self.status_code, self._b = status, body if body is not None else {}

    def json(self):
        if isinstance(self._b, Exception):
            raise self._b
        return self._b


class Sess:
    def __init__(self, *resps):
        self.resps, self.calls = list(resps), []

    def get(self, url, headers=None, params=None, timeout=None):
        self.calls.append((url, headers, params))
        r = self.resps.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _meta_row(cid="1", name="Camp", imp=1000, clk=50, spend=30, acts=None, freq=1.5):
    return {"campaign_id": cid, "campaign_name": name, "impressions": str(imp), "clicks": str(clk), "inline_link_clicks": str(clk),
            "spend": str(spend), "frequency": str(freq), "reach": "800", "account_currency": "ARS",
            "actions": acts or [], "action_values": [{"action_type": "purchase", "value": "900"}]}


def test_meta_insights_paging_header_token_and_result_type():
    s = Sess(Resp(200, {"data": [_meta_row(acts=[{"action_type": "lead", "value": "4"}, {"action_type": "purchase", "value": "3"}])],
                        "paging": {"next": "https://graph.facebook.com/next"}}),
             Resp(200, {"data": [_meta_row(cid="2", acts=[{"action_type": "lead", "value": "2"}])]}))
    rows = ads.MetaAdsClient("TOK123", session=s).insights("act_999", "2026-11-01", "2026-11-28")
    assert len(rows) == 2 and rows[0]["conversions"] == 3 and rows[0]["conv_type"] == "compras" and rows[0]["value"] == 900
    assert rows[1]["conv_type"] == "clientes potenciales" and rows[1]["value"] == 0
    url, headers, params = s.calls[0]
    assert url.endswith("/act_999/insights") and headers == {"Authorization": "Bearer TOK123"}
    assert "TOK123" not in json.dumps(params) and json.loads(params["time_range"]) == {"since": "2026-11-01", "until": "2026-11-28"}
    assert s.calls[1][0] == "https://graph.facebook.com/next" and s.calls[1][2] is None


def test_errors_never_include_the_secret_or_the_url():
    for resp, text in ((Resp(401, {"error": {"message": "Invalid OAuth access token SECRETTOK"}}), "no es válida"),
                       (Resp(403, {}), "no tiene permiso"), (Resp(429, {}), "límite"), (Resp(200, ValueError("x")), "no es JSON")):
        with pytest.raises(ads.AdsError) as e:
            ads.MetaAdsClient("SECRETTOK", session=Sess(resp)).accounts()
        assert text in str(e.value) and "SECRETTOK" not in str(e.value) and "graph.facebook" not in str(e.value)
    with pytest.raises(ads.AdsError) as e:
        ads.ChatGptAdsClient("KEY9", session=Sess(requests.ConnectionError("https://api.ads.openai.com KEY9"))).insights("2026-11-01", "2026-11-28")
    assert "KEY9" not in str(e.value) and "http" not in str(e.value)
    with pytest.raises(ads.AdsError):
        ads.MetaAdsClient("").accounts()


def test_chatgpt_request_shape_and_parsing():
    s = Sess(Resp(200, {"account_currency": "USD", "data": [{"campaign_id": "c1", "campaign_name": "Ropa", "impressions": 2000, "clicks": 80,
                                                           "spend": "12.50", "conversions": 4, "order_created_attributed_sales": "100.00"}]}))
    rows = ads.ChatGptAdsClient("K", session=s).insights("2026-11-01", "2026-11-28")
    assert rows[0]["spend"] == 12.5 and rows[0]["conversions"] == 4 and rows[0]["value"] == 100 and rows[0]["currency"] == "USD"
    url, headers, params = s.calls[0]
    assert url == "https://api.ads.openai.com/v1/ad_account/insights" and headers["Authorization"] == "Bearer K"
    d = dict((k, v) for k, v in params if k != "fields[]")
    assert d["aggregation_level"] == "campaign" and d["time_granularity"] == "none"
    assert json.loads(d["time_ranges[]"]) == {"type": "date_range", "since": "2026-11-01", "until": "2026-11-28", "timezone": "UTC"}
    assert ("fields[]", "spend") in params
    assert ads.ChatGptAdsClient("K", session=Sess(Resp(200, {"data": "raro"}))).insights("a", "b") == []


def test_windows_end_yesterday_and_summary_ratios():
    (cs, ce), (ps, pe) = ads.windows(date(2026, 11, 30))
    assert (cs, ce, ps, pe) == ("2026-11-02", "2026-11-29", "2026-10-05", "2026-11-01")
    t = ads.summarize([{"impressions": 1000, "clicks": 50, "spend": 100, "conversions": 5, "value": 300, "frequency": 2, "reach": 0},
                       {"impressions": 1000, "clicks": 50, "spend": 100, "conversions": 5, "value": 0, "frequency": 4, "reach": 0}])
    assert t["ctr"] == 0.05 and t["cpa"] == 20 and t["cvr"] == 0.1 and t["roas"] == 1.5 and t["frequency"] == 3


def _row(spend, clicks, conv, imp=10000, name="C", cid="1", freq=1.0, ctype="compras", value=0):
    return {"id": cid, "name": name, "impressions": imp, "clicks": clicks, "spend": spend, "conversions": conv, "value": value,
            "reach": 0, "frequency": freq, "conv_type": ctype, "currency": "ARS"}


def _res(cur, prev, key="meta"):
    r = CrawlResult(name="x", domain="https://x.com/", mode="own")
    r.ads[key] = {"platform": key, "currency": "ARS", "start": "2026-11-02", "end": "2026-11-29", "prev_start": "2026-10-05",
                  "prev_end": "2026-11-01", "cur": cur, "prev": prev, "daily": []}
    return r


def _acts(r, issues=()):
    return {a["id"]: a for a in build_actions(r, list(issues), None, [])}


def test_no_conversions_is_p0_and_blocks_other_paid_advice():
    a = _acts(_res([_row(500, 300, 0)], [_row(400, 250, 0)]))
    assert a["X-PAID-meta-001"]["prioridad"] == "P0" and a["X-PAID-meta-001"]["plataforma"] == "Pauta: Meta"
    assert not any(k.startswith("X-PAID-meta-00") and k != "X-PAID-meta-001" for k in a)


def test_cpa_rise_names_fatigue_when_frequency_high_and_scale_without_return():
    a = _acts(_res([_row(900, 400, 10, freq=4.0)], [_row(400, 380, 12, freq=2.0)]))
    assert a["X-PAID-meta-003"]["prioridad"] == "P1" and "frecuencia" in a["X-PAID-meta-003"]["hipotesis"]
    assert a["X-PAID-meta-004"]["prioridad"] == "P1" and a["X-PAID-meta-006"]["prioridad"] == "P2"


def test_low_conversion_rate_crosses_with_site_speed_and_roas_needs_margin():
    from seo_auditor.models import Issue
    r = _res([_row(300, 500, 3, value=900)], [_row(300, 500, 3)], key="chatgpt")
    a = _acts(r, [Issue("PERF-001", "https://x.com/", "high", "performance", "lcp")])
    assert "PERF-001" in a["X-PAID-chatgpt-002"]["evidencia"] and a["X-PAID-chatgpt-002"]["plataforma"] == "Pauta: ChatGPT"
    assert a["X-PAID-chatgpt-007"]["certeza"] == "opinión"


def test_campaign_burning_budget_and_paid_changes_and_rows():
    cur = [_row(300, 200, 12, name="A", cid="a"), _row(200, 100, 0, name="B", cid="b")]
    r = _res(cur, [_row(300, 200, 12, name="A", cid="a")])
    a = _acts(r)
    assert a["X-PAID-meta-005:b"]["prioridad"] == "P1"
    ch = {c["metrica"]: c for c in paid_changes(r)}
    assert "Pauta: Meta · Gasto" in ch and ch["Pauta: Meta · Gasto"]["certeza"] == "inferencia"
    rows = pauta_rows(r, PAUTA_COLUMNS)
    assert all(len(x) == len(PAUTA_COLUMNS) for x in rows)
    assert {x[1] for x in rows} == {"cuenta", "campaña"} and {x[4] for x in rows} == {"actual", "anterior"}


class PostSess(Sess):
    def post(self, url, headers=None, json=None, timeout=None, params=None):
        self.calls.append((url, headers, json))
        return self.resps.pop(0)


def test_tiktok_header_paging_and_error_code_without_leaking_token():
    row = lambda cid, spend: {"dimensions": {"campaign_id": cid}, "metrics": {"campaign_name": "T" + cid, "impressions": "1000", "clicks": "40",
                                                                              "spend": spend, "conversion": "2", "currency": "ARS"}}
    s = Sess(Resp(200, {"code": 0, "data": {"list": [row("1", "10.5")], "page_info": {"total_page": 2}}}),
             Resp(200, {"code": 0, "data": {"list": [row("2", "4")], "page_info": {"total_page": 2}}}))
    rows = ads.TikTokAdsClient("TTOK", session=s).insights("777", "2026-11-01", "2026-11-28")
    assert [r["spend"] for r in rows] == [10.5, 4] and rows[0]["conversions"] == 2 and rows[0]["clicks"] == 40
    assert s.calls[0][1] == {"Access-Token": "TTOK"} and "TTOK" not in json.dumps(s.calls[0][2]) and s.calls[1][2]["page"] == 2
    with pytest.raises(ads.AdsError) as e:
        ads.TikTokAdsClient("TTOK", session=Sess(Resp(200, {"code": 40105, "message": "Access token is invalid"}))).insights("1", "a", "b")
    assert "40105" in str(e.value) and "TTOK" not in str(e.value)


def test_google_ads_micros_headers_body_and_lost_share():
    class Acc:
        def access_token(self):
            return "ACCTOK"
    res = {"results": [{"customer": {"currencyCode": "ARS"}, "campaign": {"id": "5", "name": "Search"},
                        "metrics": {"impressions": "1000", "clicks": "80", "costMicros": "25000000", "conversions": 4.5,
                                    "conversionsValue": 900, "searchBudgetLostImpressionShare": 0.4, "searchRankLostImpressionShare": 0.1}}]}
    s = PostSess(Resp(200, res))
    rows = ads.GoogleAdsClient(Acc(), "DEV", "123-456-7890", session=s).insights("111-222-3333", "2026-11-01", "2026-11-28")
    assert rows[0]["spend"] == 25 and rows[0]["conversions"] == 4.5 and rows[0]["is_lost_budget"] == 0.4 and rows[0]["currency"] == "ARS"
    url, headers, body = s.calls[0]
    assert "/customers/1112223333/googleAds:search" in url
    assert headers == {"Authorization": "Bearer ACCTOK", "developer-token": "DEV", "login-customer-id": "1234567890"}
    assert "BETWEEN '2026-11-01' AND '2026-11-28'" in body["query"]
    # sin developer token ni cuenta administradora no se envían esas cabeceras
    s2 = PostSess(Resp(200, {"resourceNames": []}))
    s2.get = lambda *a, **k: Resp(200, {"resourceNames": ["customers/99"]})
    assert ads.GoogleAdsClient(Acc(), session=s2).accessible() == ["99"]


def test_google_lost_impression_share_rules_need_conversions():
    cur = [dict(_row(300, 200, 12), is_lost_budget=0.5, is_lost_rank=0.5)]
    prv = [dict(_row(300, 200, 12), is_lost_budget=0.1, is_lost_rank=0.2)]
    a = _acts(_res(cur, prv, key="google"))
    assert a["X-PAID-google-008"]["prioridad"] == "P2" and a["X-PAID-google-009"]["plataforma"] == "Pauta: Google"
    a = _acts(_res([dict(cur[0], conversions=0)], prv, key="google"))
    assert "X-PAID-google-008" not in a and a["X-PAID-google-001"]["prioridad"] == "P0"
