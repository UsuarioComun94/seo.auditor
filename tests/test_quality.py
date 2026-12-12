"""Calidad on-page, schema, Core Web Vitals en tres niveles e indexación real (sin red)."""

from seo_auditor.checks import geo_schema_gaps, run_checks
from seo_auditor.gsc import inspect_urls, pick_inspection_urls
from seo_auditor.models import CrawlResult, PageRecord
from seo_auditor.parser import parse_html
from seo_auditor.rules import load_rules

RULES = load_rules()
BASE = "https://x.com/"


def _page(path="", **kw):
    d = dict(url=BASE + path, status=200, is_html=True, content_type="text/html", title="Un título correcto para la página",
             meta_description="d" * 100, h1_count=1, in_sitemap=True)
    d.update(kw)
    return PageRecord(**d)


def _run(pages, **extra):
    r = CrawlResult(name="x", domain=BASE, mode="own", pages={p.url: p for p in pages})
    for k, v in extra.items():
        setattr(r, k, v)
    return {(i.rule_id, i.url) for i in run_checks(r, RULES)}


def test_parser_collects_heading_levels_and_image_dims():
    p = parse_html('<html><body><h1>a</h1><h2>b</h2><h4>c</h4><img src="/a.png" alt="x" width="10" height="10"><img src="/b.png" alt="y"></body></html>', BASE)
    assert p.heading_levels == [1, 2, 4]
    assert [i["has_dims"] for i in p.images] == [True, False]


def test_title_and_description_length():
    got = _run([_page("a", title="t" * 70), _page("b", title="corto"), _page("c", meta_description="x" * 200),
                _page("d", meta_description="x" * 20), _page("e")])
    assert ("ONP-008", BASE + "a") in got and ("ONP-008", BASE + "b") in got
    assert ("ONP-009", BASE + "c") in got and ("ONP-009", BASE + "d") in got
    assert not any(u == BASE + "e" and r in ("ONP-008", "ONP-009") for r, u in got)


def test_duplicate_description_heading_skip_and_image_dims():
    imgs = [{"src": f"{BASE}{n}.png", "has_alt": True, "has_dims": False} for n in range(3)]
    got = _run([_page("a", meta_description="igual " * 12), _page("b", meta_description="igual " * 12),
                _page("c", heading_levels=[1, 2, 4], images=imgs), _page("d", heading_levels=[1, 2, 3, 2, 3])])
    assert ("ONP-010", BASE + "a") in got and ("ONP-010", BASE + "b") in got
    assert ("ONP-011", BASE + "c") in got and ("ONP-011", BASE + "d") not in got
    assert ("ONP-012", BASE + "c") in got


def test_schema_gaps_only_for_valid_blocks():
    ok = '{"@type":"Product","name":"A","offers":{"@type":"Offer"}}'
    bad = '{"@type":"Product","name":"A"}'
    biz = '{"@type":"LocalBusiness","name":"Café"}'
    assert geo_schema_gaps([ok]) == []
    assert geo_schema_gaps([bad]) == ["Product sin offers, review o aggregateRating"]
    assert geo_schema_gaps([biz]) == ["Negocio local sin address"]
    assert geo_schema_gaps(["{roto"]) == []                       # la sintaxis la juzga SCH-001


def test_cwv_needs_improvement_tier_is_separate_from_poor():
    row = {"url": BASE, "strategy": "mobile", "error": "", "score": 80, "lcp_ms": 3000, "cls": 0.15, "tbt_ms": 100,
           "ttfb_ms": 200, "field": {"inp_ms": 300}}
    good = {"url": BASE + "g", "strategy": "mobile", "error": "", "score": 90, "lcp_ms": 2000, "cls": 0.05, "tbt_ms": 50,
            "ttfb_ms": 200, "field": {}}
    poor = {"url": BASE + "p", "strategy": "mobile", "error": "", "score": 90, "lcp_ms": 5000, "cls": 0.05, "tbt_ms": 50,
            "ttfb_ms": 200, "field": {}}
    got = _run([_page()], perf=[row, good, poor])
    assert ("PERF-006", BASE) in got and ("PERF-006", BASE + "g") not in got
    assert ("PERF-001", BASE + "p") in got and ("PERF-006", BASE + "p") not in got


def test_indexing_rules_from_inspection():
    ins = [{"url": BASE + "a", "verdict": "NEUTRAL", "coverage": "Rastreada: actualmente sin indexar", "google_canonical": "", "user_canonical": ""},
           {"url": BASE + "b", "verdict": "PASS", "coverage": "Enviada e indexada", "google_canonical": BASE + "z", "user_canonical": BASE + "b"},
           {"url": BASE + "c", "verdict": "PASS", "coverage": "Enviada e indexada", "google_canonical": BASE + "c", "user_canonical": BASE + "c"}]
    got = _run([_page("a"), _page("b"), _page("c")], gsc={"pages": [], "inspection": ins}, gsc_status="ok")
    assert ("GSC-004", BASE + "a") in got and ("GSC-004", BASE + "c") not in got
    assert ("GSC-005", BASE + "b") in got and ("GSC-005", BASE + "c") not in got


def test_inspect_urls_stops_on_quota_and_skips_empty():
    class Err(Exception):
        status = 429

    class Svc:
        n = 0

        def urlInspection(self):
            return self

        def index(self):
            return self

        def inspect(self, body):
            Svc.n += 1
            n = Svc.n

            def run():
                if n == 3:
                    raise Err()
                if n == 2:
                    return {}
                return {"inspectionResult": {"indexStatusResult": {"verdict": "PASS", "coverageState": "ok", "googleCanonical": body["inspectionUrl"]}}}
            return type("E", (), {"execute": lambda s: run()})()

    out = inspect_urls(Svc(), "sc-domain:x.com", [BASE + str(i) for i in range(10)])
    assert [o["url"] for o in out] == [BASE + "0"] and Svc.n == 3        # el 2.º vino vacío y el 3.º agotó el cupo


def test_pick_inspection_urls_prefers_traffic_and_sitemap():
    r = CrawlResult(name="x", domain=BASE, mode="own", pages={p.url: p for p in [_page("a"), _page("b"), _page("c", in_sitemap=False)]})
    r.gsc = {"pages": [{"key": BASE + "b", "impressions": 50}, {"key": BASE + "a", "impressions": 5}]}
    assert pick_inspection_urls(r) == [BASE + "b", BASE + "a"]
