"""GEO: matriz de bots de IA y reglas GEO-*. Cada regla con patrón y contraparte que no debe disparar."""

import json

from seo_auditor import geo
from seo_auditor.checks import run_checks
from seo_auditor.models import CrawlResult, PageRecord
from seo_auditor.parser import parse_html
from seo_auditor.rules import load_rules
from seo_auditor.urls import Scope

RULES = load_rules()
BASE = "https://x.com/"


def page(url=BASE, **kw):
    kw.setdefault("status", 200)
    kw.setdefault("is_html", True)
    kw.setdefault("lang", "es")
    kw.setdefault("has_viewport", True)
    return PageRecord(url=url, **kw)


def run(pages, mode="own", robots=None):
    r = CrawlResult(name="c", domain=BASE, mode=mode, robots_url=BASE + "robots.txt" if robots is not None else "",
                    robots_text=robots or "")
    r.pages = {p.url: p for p in pages}
    issues = run_checks(r, RULES, Scope(BASE))
    return r, issues


def ids(issues, rule=None):
    return [i for i in issues if rule is None or i.rule_id == rule]


def state(r, bot):
    return next(b["estado"] for b in r.ai_bots if b["bot"] == bot)


def test_matrix_blocked_partial_allowed_and_user_agent_groups():
    robots = "User-agent: GPTBot\nDisallow: /\n\nUser-agent: PerplexityBot\nDisallow: /blog\n\nUser-agent: *\nAllow: /\n"
    r, _ = run([page(), page(BASE + "blog/a")], robots=robots)
    assert state(r, "GPTBot") == "bloqueado"
    assert state(r, "PerplexityBot") == "parcial"
    assert state(r, "OAI-SearchBot") == "permitido"


def test_matrix_without_robots_txt():
    r, _ = run([page()], robots="")
    assert {b["estado"] for b in r.ai_bots} == {"sin robots.txt"}


def test_geo001_search_bot_blocked_but_training_block_is_not_an_error():
    r, issues = run([page()], robots="User-agent: OAI-SearchBot\nDisallow: /\n")
    assert ids(issues, "GEO-001") and "OAI-SearchBot" in ids(issues, "GEO-001")[0].detail
    r, issues = run([page()], robots="User-agent: GPTBot\nDisallow: /\nUser-agent: ClaudeBot\nDisallow: /\n")
    assert not ids(issues, "GEO-001")


def test_geo_rules_do_not_run_on_competitors():
    _, issues = run([page(rendered_only=True, main_word_count=400, raw_word_count=2)], mode="competitor",
                    robots="User-agent: PerplexityBot\nDisallow: /\n")
    assert not [i for i in issues if i.rule_id.startswith("GEO-")]


def test_geo002_js_only_content_and_normal_counterpart():
    _, issues = run([page(rendered_only=True, main_word_count=400, raw_word_count=3)])
    assert ids(issues, "GEO-002")
    _, issues = run([page(main_word_count=400, raw_word_count=380)])
    assert not ids(issues, "GEO-002")


def test_geo003_nosnippet_variants():
    for robots in ("nosnippet", "index, max-snippet:0", "noindex,nosnippet"):
        _, issues = run([page(meta_robots=robots)])
        assert ids(issues, "GEO-003") or "noindex" in robots
    _, issues = run([page(meta_robots="index, max-snippet:160")])
    assert not ids(issues, "GEO-003")


def test_geo004_article_needs_author_and_dates():
    bad = json.dumps({"@context": "https://schema.org", "@type": "BlogPosting", "headline": "x"})
    good = json.dumps({"@type": "Article", "author": {"@type": "Person", "name": "Ana"},
                       "datePublished": "2026-01-01", "dateModified": "2026-02-01"})
    _, issues = run([page(), page(BASE + "a", jsonld=[bad]), page(BASE + "b", jsonld=[good])])
    hit = ids(issues, "GEO-004")
    assert [i.url for i in hit] == [BASE + "a"] and "author" in hit[0].detail


def test_geo004_reads_graph_nodes():
    graph = json.dumps({"@graph": [{"@type": "WebSite"}, {"@type": "NewsArticle", "datePublished": "2026-01-01"}]})
    _, issues = run([page(), page(BASE + "n", jsonld=[graph])])
    assert ids(issues, "GEO-004")


def test_geo005_org_sameas():
    org = json.dumps({"@type": "Organization", "name": "X"})
    ok = json.dumps({"@type": "Organization", "name": "X", "sameAs": ["https://linkedin.com/company/x"]})
    _, issues = run([page(jsonld=[org])])
    assert ids(issues, "GEO-005")
    _, issues = run([page(jsonld=[ok])])
    assert not ids(issues, "GEO-005")


def test_geo006_long_page_without_subheadings():
    _, issues = run([page(), page(BASE + "l", main_word_count=900, subheading_count=0)])
    assert [i.url for i in ids(issues, "GEO-006")] == [BASE + "l"]
    _, issues = run([page(), page(BASE + "l", main_word_count=900, subheading_count=4),
                     page(BASE + "s", main_word_count=200)])
    assert not ids(issues, "GEO-006")


def test_parser_counts_h2_h3():
    p = parse_html("<html><body><h1>a</h1><h2>b</h2><h3>c</h3><h4>d</h4></body></html>", BASE)
    assert p.subheading_count == 2


def test_no_llms_txt_rule_on_purpose():
    assert not [r for r in RULES if "llms" in r.lower() or "llms" in RULES[r].name]
    assert all(RULES[r].category == "geo" for r in RULES if r.startswith("GEO-"))
    assert geo.SEARCH_BOTS == ["OAI-SearchBot", "Claude-SearchBot", "PerplexityBot"]


# ---------- de punta a punta: servidor real -> rastreo -> reglas -> Dashboard ----------
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from conftest import local_config

from seo_auditor.crawler import Crawler
from seo_auditor.report import build_tabs, load_schema

ROBOTS = "User-agent: PerplexityBot\nDisallow: /\n\nUser-agent: GPTBot\nDisallow: /\n"
HOME = ('<html lang="es"><head><title>Inicio</title><meta name="viewport" content="width=device-width">'
        '<meta name="robots" content="nosnippet"></head><body><h1>Hola</h1><p>%s</p><a href="/art">nota</a></body></html>'
        % ("palabra " * 50))
ART = ('<html lang="es"><head><title>Nota</title><meta name="viewport" content="width=device-width">'
       '<script type="application/ld+json">{"@type":"Article","headline":"x"}</script></head>'
       '<body><h1>Nota</h1><p>%s</p></body></html>' % ("texto " * 700))


@pytest.fixture()
def geo_site():
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            body, status, ctype = {"/robots.txt": (ROBOTS, 200, "text/plain"), "/": (HOME, 200, "text/html"),
                                   "/art": (ART, 200, "text/html")}.get(self.path, ("no", 404, "text/plain"))
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.end_headers()
            self.wfile.write(body.encode())

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/"
    srv.shutdown()


def test_end_to_end_geo(geo_site):
    cfg = local_config(geo_site, "own")
    res = Crawler(cfg).run()
    issues = run_checks(res, RULES, Scope(geo_site))
    found = {i.rule_id for i in issues if i.rule_id.startswith("GEO-")}
    assert {"GEO-001", "GEO-003", "GEO-004", "GEO-006"} <= found
    assert "GEO-002" not in found            # sin renderizador no hay comparación: no se inventa el hallazgo
    schema = load_schema()
    tabs = build_tabs(res, issues, "R1", schema=schema)
    rows = tabs["Dashboard"]
    bots = {r[1]: r[2] for r in rows if r[0] == "ia_bot"}
    assert bots["PerplexityBot"] == "bloqueado" and bots["GPTBot"] == "bloqueado" and bots["OAI-SearchBot"] == "permitido"


JS_HOME = ('<html lang="es"><head><title>App</title><meta name="viewport" content="width=device-width"></head>'
           '<body><div id="r"></div><script>document.getElementById("r").innerHTML="<h1>Hola</h1><p>%s</p>";</script></body></html>'
           % ("contenido " * 200))


def test_end_to_end_geo002_with_real_browser():
    from seo_auditor.render import Renderer, RenderUnavailable
    rend = Renderer("seo-auditor-test", allow_private=True)
    try:
        rend.start()
    except RenderUnavailable as exc:              # sin navegador en este equipo: no se puede probar
        pytest.skip(f"sin navegador: {exc}")

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            ok = self.path in ("/", "/robots.txt")
            body = JS_HOME if self.path == "/" else "User-agent: *\nAllow: /\n"
            self.send_response(200 if ok else 404)
            self.send_header("Content-Type", "text/html" if self.path == "/" else "text/plain")
            self.end_headers()
            self.wfile.write(body.encode())

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{srv.server_address[1]}/"
        res = Crawler(local_config(base, "own", render_js=True), renderer=rend).run()
        issues = run_checks(res, RULES, Scope(base))
    finally:
        srv.shutdown()
    assert any("JavaScript renderizado en 1" in n for n in res.notes), res.notes
    hit = [i for i in issues if i.rule_id == "GEO-002"]
    assert hit, [i.rule_id for i in issues]


def test_tracking_pixels_and_noscript_images_do_not_need_alt():
    html = ('<html><body><img src="/a.jpg">'
            '<noscript><img height="1" width="1" style="display:none" src="https://www.facebook.com/tr?id=1&ev=PageView&noscript=1"></noscript>'
            '<img src="https://www.google-analytics.com/collect?x=1"><img src="/dot.gif" width="1" height="1">'
            '<noscript><img src="/fallback.jpg"></noscript></body></html>')
    imgs = parse_html(html, BASE).images
    assert [i["src"] for i in imgs] == [BASE + "a.jpg"]          # solo la imagen real; la real sin alt sigue marcándose
    assert imgs[0]["has_alt"] is False


def test_onp007_content_inside_iframe_and_legit_counterparts():
    def pg(words, frames):
        return page(main_word_count=words, visible_iframes=frames)
    _, issues = run([pg(16, ["https://sites.google.com/embed/x"])])
    assert ids(issues, "ONP-007")
    _, issues = run([pg(16, ["https://www.youtube.com/embed/abc"])])           # landing de un video: legítima
    assert not ids(issues, "ONP-007")
    _, issues = run([pg(500, ["https://docs.google.com/x"])])                  # mucho texto propio + un embed
    assert not ids(issues, "ONP-007")
    _, issues = run([pg(16, ["https://www.gstatic.com/atari/embeds/abc"])])  # marco interno de Google Sites
    assert not ids(issues, "ONP-007")
    _, issues = run([pg(16, [])])
    assert not ids(issues, "ONP-007")


def test_parser_collects_visible_iframes_only():
    html = ('<html><body><iframe src="https://a.example/x"></iframe><iframe src="https://evil.example/y" width="0" height="0"></iframe>'
            '<div hidden><iframe src="https://hid.example/z"></iframe></div></body></html>')
    assert parse_html(html, BASE).visible_iframes == ["https://a.example/x"]
