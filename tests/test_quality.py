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


def test_thin_og_generic_anchors_depth_weight_compression():
    words = frozenset(f"w{n}" for n in range(200))
    anchors = [(BASE + "x", "Leer más", False)] * 3
    got = _run([_page("thin", main_word_count=40, has_og=True), _page("ok", main_word_count=400, has_og=True, main_words=words),
                _page("noog", main_word_count=400), _page("anc", main_word_count=400, has_og=True, anchors=anchors),
                _page("deep", main_word_count=400, has_og=True, depth=4),
                _page("big", main_word_count=400, has_og=True, html_bytes=40000), _page("huge", main_word_count=400, has_og=True, html_bytes=1_200_000, content_encoding="gzip"),
                _page("gz", main_word_count=400, has_og=True, html_bytes=40000, content_encoding="br")])
    assert ("ONP-013", BASE + "thin") in got and ("ONP-013", BASE + "ok") not in got
    assert ("ONP-015", BASE + "noog") in got and ("ONP-015", BASE + "ok") not in got
    assert ("ONP-016", BASE + "anc") in got
    assert ("TECH-013", BASE + "deep") in got and ("TECH-013", BASE + "ok") not in got
    assert ("TECH-014", BASE + "big") in got and ("TECH-014", BASE + "gz") not in got
    assert ("TECH-015", BASE + "huge") in got


def test_near_duplicate_content_pairs():
    a = frozenset(f"w{n}" for n in range(300))
    b = frozenset(list(a)[:290] + ["x1", "x2"])            # ~97% igual
    c = frozenset(f"z{n}" for n in range(300))
    got = _run([_page("a", main_words=a, main_word_count=300, has_og=True), _page("b", main_words=b, main_word_count=292, has_og=True),
                _page("c", main_words=c, main_word_count=300, has_og=True)])
    assert ("ONP-014", BASE + "b") in got and not any(r == "ONP-014" and u in (BASE + "a", BASE + "c") for r, u in got)


def test_site_level_https_hsts_cert_and_robots_sitemap():
    home = _page("", has_og=True, main_word_count=400)
    got = _run([home], cert_days=5, robots_status=200, robots_text="User-agent: *\nDisallow:\n", robots_url=BASE + "robots.txt")
    assert ("TECH-017", BASE) in got and ("TECH-016", BASE) in got and ("TECH-018", BASE + "robots.txt") in got
    ok = _page("", has_og=True, main_word_count=400, hsts=True)
    got = _run([ok], cert_days=90, robots_status=200, robots_text="Sitemap: https://x.com/s.xml\n", robots_url=BASE + "robots.txt")
    assert not any(r in ("TECH-016", "TECH-017", "TECH-018") for r, _ in got)
    assert ("TECH-017", BASE) in _run([ok], cert_days=-1)
    assert not any(r == "TECH-017" for r, _ in _run([ok], cert_days=None))


def test_robots_syntax_sitemap_lastmod_and_hreflang_self_and_codes():
    pages = [_page("a", hreflang=[("en", BASE + "en/a")]), _page("b", hreflang=[("es_AR", BASE + "b"), ("es-AR", BASE + "b")]),
             _page("c", hreflang=[("x-default", BASE + "c"), ("es-AR", BASE + "c")])]
    got = _run(pages, robots_status=200, robots_url=BASE + "robots.txt", robots_text="User-agent: *\nDisallow: /x\nNoindex: /y\nSitemap: https://x.com/s.xml\n",
               sitemap_urls=[BASE + str(i) for i in range(6)], sitemap_lastmod=0)
    assert ("TECH-019", BASE + "robots.txt") in got and ("TECH-020", BASE + "0") in got
    assert ("INT-002", BASE + "a") in got and ("INT-003", BASE + "b") in got
    assert not any(r in ("INT-002", "INT-003") and u == BASE + "c" for r, u in got)
    ok = _run(pages[2:], robots_status=200, robots_url=BASE + "robots.txt", robots_text="User-agent: *\nDisallow: /x\n", sitemap_urls=[BASE + str(i) for i in range(6)], sitemap_lastmod=6)
    assert not any(r in ("TECH-019", "TECH-020") for r, _ in ok)


def test_parser_first_paragraph_after_h1_and_names():
    long = "palabra " * 100
    p = parse_html(f'<html><head><meta property="og:site_name" content="Acme SA"></head><body><nav><p>{long}</p></nav><h1>Guía de SEO</h1>'
                   f'<p>Por Ana</p><p>{long}</p><p>corto uno dos tres cuatro cinco seis siete ocho</p></body></html>', BASE)
    assert p.first_para_words == 100 and p.h1_text == "Guía de SEO" and p.og_site_name == "Acme SA"


def test_geo_late_answer_and_entity_inconsistency():
    import json as J
    org = lambda n, t: f'{{"@type":"Organization","name":"{n}","telephone":"{t}"}}'
    pages = [_page("", main_word_count=400, first_para_words=120, title="Acme", jsonld=[org("Acme SA", "+54 351 1234567")]),
             _page("b", main_word_count=400, first_para_words=30, jsonld=[org("Acme Servicios", "+54 351 1234567")])]
    got = _run(pages)
    assert ("GEO-007", BASE) in got and ("GEO-007", BASE + "b") not in got and any(r == "GEO-008" for r, _ in got)
    ok = _run([_page("", main_word_count=400, first_para_words=30, title="Acme SA | Inicio", jsonld=[org("Acme SA", "351 1234567")])])
    assert not any(r in ("GEO-007", "GEO-008") for r, _ in ok)
    bad = _run([_page("", title="Otra cosa", h1_text="Hola", jsonld=[org("Acme SA", "")])])
    assert any(r == "GEO-008" for r, _ in bad)


def test_host_and_slash_variants():
    ok = _run([_page("")], host_variant={"url": "https://www.x.com/", "status": 301, "location": BASE},
              slash_variant={"url": BASE + "a/", "status": 301, "canonical": "", "page": BASE + "a", "location": BASE + "a"})
    assert not any(r in ("TECH-021", "TECH-022") for r, _ in ok)
    got = _run([_page("")], host_variant={"url": "https://www.x.com/", "status": 200, "location": ""},
               slash_variant={"url": BASE + "a/", "status": 200, "canonical": "", "page": BASE + "a"})
    assert ("TECH-021", "https://www.x.com/") in got and ("TECH-022", BASE + "a/") in got
    fine = _run([_page("")], slash_variant={"url": BASE + "a/", "status": 200, "canonical": BASE + "a", "page": BASE + "a"})
    assert not any(r == "TECH-022" for r, _ in fine)


def test_google_sites_custom_embed_counts_as_hidden_content_but_media_does_not():
    sites = "https://www.gstatic.com/atari/embeds/6b9abc/embed.html#sites-embed"
    got = _run([_page("", main_word_count=15, visible_iframes=[sites])])
    assert ("ONP-007", BASE) in [(r, u) for r, u in got] or any(r == "ONP-007" for r, _ in got)
    media = _run([_page("", main_word_count=15, visible_iframes=["https://www.youtube.com/embed/x", "https://www.gstatic.com/recaptcha/api2/x"])])
    assert not any(r == "ONP-007" for r, _ in media)


def test_parser_marks_sites_custom_embed_only_when_labeled():
    mk = lambda lbl: parse_html(f'<body><iframe src="https://www.gstatic.com/atari/embeds/abc/x.html" title="{lbl}"></iframe></body>', BASE)
    assert mk("Elemento insertado personalizado").visible_iframes[0].endswith("#sites-embed")
    assert not mk("Frame interno").visible_iframes[0].endswith("#sites-embed")
