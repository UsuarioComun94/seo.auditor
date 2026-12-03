"""Compromiso del sitio (ATK), zona gris (GRY) y buenas prácticas (WHT). Cada regla con patrón y contraparte legítima."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from conftest import local_config

from seo_auditor import attacks
from seo_auditor.checks import run_checks
from seo_auditor.crawler import Crawler, _blocks_everything
from seo_auditor.models import CrawlResult, PageRecord
from seo_auditor.parser import parse_html
from seo_auditor.rules import load_rules
from seo_auditor.state import parse_previous
from seo_auditor.urls import Scope

RULES = load_rules()
BASE = "https://x.com/"


def page(url=BASE, **kw):
    kw.setdefault("status", 200)
    kw.setdefault("is_html", True)
    kw.setdefault("lang", "es")
    kw.setdefault("has_viewport", True)
    return PageRecord(url=url, **kw)


def run(pages, mode="own", **res):
    r = CrawlResult(name="c", domain=BASE, mode=mode, **res)
    r.pages = {p.url: p for p in pages}
    return run_checks(r, RULES, Scope(BASE))


def ids(issues):
    return {i.rule_id for i in issues}


def only(issues, rule):
    return [i for i in issues if i.rule_id == rule]


# ---------- parser ----------
def test_parser_extracts_compromise_signals():
    html = ('<html lang="es"><head><meta name="viewport" content="x"></head><body><p>hola</p>'
            '<iframe src="https://evil.example/x" width="0" height="0"></iframe>'
            '<a href="https://www.amazon.com/dp/1?tag=x-20">a</a><a rel="sponsored" href="https://clickbank.net/x">b</a>'
            '<script>eval(atob("YQ=="));if(document.referrer.indexOf("google")>-1){window.location="https://spam.example/"}</script>'
            '</body></html>')
    p = parse_html(html, BASE)
    assert p.lang == "es" and p.has_viewport
    assert p.script_flags == ["eval(atob(...))"] and p.js_redirects == ["https://spam.example/"] and p.js_referrer_redirect
    assert p.hidden_iframes == ["https://evil.example/x"]
    assert p.affiliate_no_rel == ["https://www.amazon.com/dp/1?tag=x-20"]       # el que ya tiene rel=sponsored no cuenta


def test_parser_legit_scripts_and_iframes_are_quiet():
    html = ('<html><body><noscript><iframe src="https://www.googletagmanager.com/ns.html" height="0" width="0" '
            'style="display:none"></iframe></noscript><script>window.dataLayer=window.dataLayer||[];'
            'function go(){window.location="https://wa.me/5491100000000"}</script></body></html>')
    p = parse_html(html, BASE)
    assert not p.script_flags and not p.js_referrer_redirect
    assert attacks._external(p.hidden_iframes[0], "x.com") == ""                  # GTM es de confianza
    assert attacks._external(p.js_redirects[0], "x.com") == ""                    # WhatsApp también


# ---------- ATK-001 / ATK-002 ----------
def test_atk001_spam_in_title_or_text_and_legit_counterpart():
    assert "ATK-001" in ids(run([page(title="Buy cheap Viagra online")]))
    assert "ATK-001" in ids(run([page(spam_words=["viagra", "cialis", "casino"])]))
    assert "ATK-001" not in ids(run([page(title="Zapatos de cuero", spam_words=["casino"])]))   # una sola palabra: no alcanza
    assert [i for i in run([page(title="Viagra")]) if i.rule_id == "ATK-001"][0].hat == "signal"


def test_atk002_cjk_only_on_non_cjk_sites():
    home = page(main_word_count=50)
    hacked = page(BASE + "a", cjk_ratio=0.8, main_word_count=40)
    assert "ATK-002" in ids(run([home, hacked]))
    assert "ATK-002" not in ids(run([page(cjk_ratio=0.9, lang="ja", main_word_count=50), page(BASE + "a", cjk_ratio=0.9, main_word_count=40, lang="ja")]))
    assert "ATK-002" not in ids(run([home, page(BASE + "b", cjk_ratio=0.8, main_word_count=3)]))  # muy poco texto


# ---------- ATK-003 / 004 ----------
def test_atk003_external_redirects_but_not_internal_or_safe():
    assert "ATK-003" in ids(run([page(BASE + "a", redirect_to="https://spam-site.example/", redirect_kind="http", status=301, is_html=False)]))
    assert "ATK-003" in ids(run([page(js_redirects=["https://spam-site.example/"])]))
    assert "ATK-003" not in ids(run([page(BASE + "a", redirect_to="https://www.x.com/a", redirect_kind="http", status=301, is_html=False)]))
    assert "ATK-003" not in ids(run([page(BASE + "a", redirect_to="https://wa.me/1", redirect_kind="http", status=302, is_html=False)]))
    assert "ATK-003" not in ids(run([page(BASE + "a", redirect_to="https://shop.x.com/", redirect_kind="http", status=302, is_html=False)]))


def test_atk004_script_referrer_redirect_and_probe():
    assert "ATK-004" in ids(run([page(js_referrer_redirect=True)]))
    assert "ATK-004" in ids(run([page()], referrer_probe=[{"url": BASE, "status": 302, "location": "https://spam-site.example/"}]))
    assert "ATK-004" not in ids(run([page()], referrer_probe=[{"url": BASE, "status": 302, "location": "https://x.com/es"}]))
    assert "ATK-004" not in ids(run([page(js_referrer_redirect=True)], mode="competitor"))   # sondeo solo en propios


# ---------- ATK-005 / 006 / 010 ----------
def test_atk005_006_010():
    assert "ATK-005" in ids(run([page(script_flags=["eval(atob(...))"])]))
    assert "ATK-006" in ids(run([page(hidden_iframes=["https://evil.example/x"])]))
    assert "ATK-006" not in ids(run([page(hidden_iframes=["https://www.googletagmanager.com/ns.html"])]))
    assert "ATK-010" in ids(run([page(canonical="https://otro-sitio.example/")]))
    assert "ATK-010" not in ids(run([page(canonical="https://www.x.com/")]))


# ---------- ATK-007 / 008 / 009 ----------
def test_robots_blocks_everything_parser():
    assert _blocks_everything("User-agent: *\nDisallow: /")
    assert not _blocks_everything("User-agent: *\nDisallow: /admin\nDisallow: /tmp")
    assert not _blocks_everything("User-agent: BadBot\nDisallow: /\n\nUser-agent: *\nDisallow:")
    assert not _blocks_everything("User-agent: *\nDisallow: /\nAllow: /")


def test_atk007_008_009():
    assert "ATK-007" in ids(run([page()], robots_blocks_all=True, robots_url=BASE + "robots.txt"))
    assert "ATK-007" not in ids(run([page()]))
    assert "ATK-008" in ids(run([page(meta_robots="noindex")]))
    assert "ATK-008" not in ids(run([page(), page(BASE + "a", meta_robots="noindex")]))
    many = [page()] + [page(BASE + f"p{i}", meta_robots="noindex" if i < 3 else "") for i in range(8)]
    assert "ATK-009" in ids(run(many))
    few = [page()] + [page(BASE + f"p{i}", meta_robots="noindex" if i < 1 else "") for i in range(8)]
    assert "ATK-009" not in ids(run(few))
    assert not ids(run(many, mode="competitor")) & {"ATK-007", "ATK-008", "ATK-009"}


# ---------- ATK-011 / 012 / 013: contra la corrida anterior ----------
def _prev(urls, title="Antes", status=200):
    cols = ["url", "status", "title"]
    return parse_previous([], [], "x.com", [], [], [[u, status, title] for u in urls], cols).pages


def _diff(pages, prev, mode="own", truncated=False):
    r = CrawlResult(name="c", domain=BASE, mode=mode, truncated=truncated)
    r.pages = {p.url: p for p in pages}
    return attacks.diff_signals(r, prev, RULES, mode)


def test_atk011_url_spike_and_normal_growth():
    old = [BASE] + [BASE + f"p{i}" for i in range(20)]
    prev = _prev(old)
    spam = [page(u, title="Antes") for u in old] + [page(BASE + f"spam{i}.html", title="x") for i in range(25)]
    assert "ATK-011" in ids(_diff(spam, prev))
    grow = [page(u, title="Antes") for u in old] + [page(BASE + "nueva", title="x")]
    assert not _diff(grow, prev)
    assert not _diff(spam, prev, mode="competitor") and not _diff(spam, prev, truncated=True)
    assert not _diff(spam, _prev(old[:5]))                       # sin historial suficiente


def test_atk012_mass_title_change_vs_single_edit():
    old = [BASE] + [BASE + f"p{i}" for i in range(11)]
    prev = _prev(old)
    changed = [page(u, title="Comprar pastillas") for u in old]
    assert "ATK-012" in ids(_diff(changed, prev))
    one = [page(u, title="Antes" if i else "Nuevo") for i, u in enumerate(old)]
    assert not _diff(one, prev)


def test_atk013_mass_loss_vs_few_errors():
    old = [BASE] + [BASE + f"p{i}" for i in range(11)]
    prev = _prev(old)
    gone = [page(u, title="Antes", status=404) for u in old]
    assert "ATK-013" in ids(_diff(gone, prev))
    some = [page(u, title="Antes", status=404 if i == 3 else 200) for i, u in enumerate(old)]
    assert not _diff(some, prev)


# ---------- zona gris ----------
def test_gry001_keyword_stuffing():
    assert "GRY-001" in ids(run([page(title="zapatos baratos | zapatos online | zapatos de cuero | comprar zapatos")]))
    assert "GRY-001" not in ids(run([page(title="Zapatos de cuero hechos a mano | Calzado Perez")]))
    assert "GRY-001" in ids(run([page(meta_description="zapatos, zapatillas, botas, sandalias, ojotas, pantuflas, mocasines, borcegos, alpargatas")]))


def test_gry002_affiliates_only_without_rel():
    assert "GRY-002" in ids(run([page(affiliate_no_rel=["https://amazon.com/x?tag=a"])]))
    assert "GRY-002" not in ids(run([page()]))


def test_gry003_self_reviews_only_for_business_types():
    biz = '{"@context":"https://schema.org","@type":"LocalBusiness","name":"X","aggregateRating":{"@type":"AggregateRating","ratingValue":"5","reviewCount":"9"}}'
    prod = '{"@context":"https://schema.org","@type":"Product","name":"X","aggregateRating":{"@type":"AggregateRating","ratingValue":"5","reviewCount":"9"}}'
    assert "GRY-003" in ids(run([page(jsonld=[biz])]))
    assert "GRY-003" not in ids(run([page(jsonld=[prod])]))              # reseñas de producto: uso permitido
    assert "GRY-003" not in ids(run([page(jsonld=["{ roto"])]))


def test_gry004_thin_content_at_scale():
    thin = [page()] + [page(BASE + f"p{i}", main_word_count=30) for i in range(7)]
    assert "GRY-004" in ids(run(thin))
    rich = [page()] + [page(BASE + f"p{i}", main_word_count=400) for i in range(7)]
    assert "GRY-004" not in ids(run(rich))
    unmeasured = [page()] + [page(BASE + f"p{i}", main_word_count=0) for i in range(7)]      # JS sin renderizar: no se sabe
    assert "GRY-004" not in ids(run(unmeasured))


# ---------- buenas prácticas white hat ----------
def test_white_practices_and_modes():
    bare = page(lang="", has_viewport=False, anchors=[("https://x.com/a", "Productos", False)] * 3)
    got = ids(run([bare]))
    assert {"WHT-001", "WHT-002", "WHT-003", "WHT-004", "TECH-012"} - {"TECH-012"} <= got
    good = page(anchors=[("https://x.com/contacto", "Contacto", False), ("https://x.com/nosotros", "Nosotros", False),
                         ("https://x.com/privacidad", "Privacidad", False)],
                jsonld=['{"@type":"Organization","name":"X"}'])
    assert not ids(run([good])) & {"WHT-001", "WHT-002", "WHT-003", "WHT-004"}
    assert not ids(run([bare], mode="competitor")) & {"WHT-001", "WHT-002", "WHT-003", "WHT-004", "WHT-005"}
    assert "WHT-005" in ids(run([page("http://x.com/")]))
    assert all(i.hat == "white" for i in run([bare]) if i.rule_id.startswith("WHT"))


def test_new_signals_stay_out_of_the_score_and_comparable():
    from seo_auditor.score import compute_comparable_score, compute_score
    pages = [page(title="Buy cheap Viagra online", hidden_iframes=["https://evil.example/x"])]
    issues = run(pages)
    sig = [i for i in issues if i.rule_id.startswith(("ATK", "GRY"))]
    assert sig and all(i.hat == "signal" for i in sig)
    base = compute_score([i for i in issues if i.hat == "white"], 1, {"critical": 10, "high": 5, "medium": 2, "low": 1}, 2.0)
    assert compute_score(issues, 1, {"critical": 10, "high": 5, "medium": 2, "low": 1}, 2.0) == base
    comp = compute_comparable_score(issues, 1, {"critical": 10, "high": 5, "medium": 2, "low": 1}, RULES, 2.0)
    assert comp == 100 or comp >= base                    # las reglas nuevas solo own/client no entran al comparable


def test_every_new_rule_has_recommendation_and_policy():
    from seo_auditor.checks import RECOMMENDATIONS
    for rid, r in RULES.items():
        if rid.startswith(("ATK", "GRY", "WHT")) or rid == "TECH-012":
            assert RECOMMENDATIONS.get(rid), rid
            if r.hat == "signal":
                assert attacks.POLICY_BY_RULE.get(rid) in attacks.POLICY, rid


# ---------- de punta a punta: un sitio "hackeado" real en localhost ----------
HACKED = {
    "/": ('<html lang="es"><head><title>Tienda Perez</title><meta name="viewport" content="x"></head><body>'
          '<p>Bienvenidos a la tienda</p><a href="/a">a</a>'
          '<iframe src="https://evil.example/ad" width="0" height="0"></iframe>'
          '<script>eval(atob("YQ=="))</script></body></html>'),
    "/a": '<html lang="es"><head><title>Buy cheap Viagra online</title></head><body><p>texto</p></body></html>',
}


class _Hacked(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        _Hacked.seen.append(dict(self.headers))
        if self.path == "/robots.txt":
            body, status, headers = b"User-agent: *\nAllow: /\n", 200, {}
        elif self.path in HACKED and "google" in self.headers.get("Referer", "") and self.path == "/":
            body, status, headers = b"", 302, {"Location": "https://spam-site.example/"}
        elif self.path in HACKED:
            body, status, headers = HACKED[self.path].encode(), 200, {}
        else:                                     # catch-all: cualquier URL responde 200 (soft 404)
            body, status, headers = b"<html><head><title>x</title></head><body>hola</body></html>", 200, {}
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    do_HEAD = do_GET


@pytest.fixture
def hacked_site():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Hacked)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}/"
    httpd.shutdown()
    httpd.server_close()


def test_end_to_end_hacked_site_is_flagged(hacked_site):
    res = Crawler(local_config(hacked_site, "own")).run()
    issues = run_checks(res, RULES, Scope(hacked_site))
    found = ids(issues)
    assert {"ATK-001", "ATK-004", "ATK-005", "ATK-006", "TECH-012"} <= found
    assert all(i.hat == "signal" for i in issues if i.rule_id.startswith("ATK"))
    # la prueba de buscador manda un Referer pero NUNCA un user-agent de Googlebot
    assert any("redirección por origen" in n for n in res.notes)


def test_probes_never_use_googlebot_and_competitor_mode_sends_none(hacked_site):
    _Hacked.seen.clear()
    Crawler(local_config(hacked_site, "own")).run()
    assert any(h.get("Referer") for h in _Hacked.seen)                       # sondeo de buscador en propios
    assert not any("Googlebot" in h.get("User-Agent", "") for h in _Hacked.seen)
    _Hacked.seen.clear()
    res = Crawler(local_config(hacked_site, "competitor", delay_seconds=2.0, max_urls=2)).run()
    assert not any(h.get("Referer") for h in _Hacked.seen)
    assert not res.soft404 and not res.referrer_probe
    assert not any(u.endswith(tuple("0123456789abcdef")) and "seo-auditor-prueba" in u for u in res.pages)


def test_doorway_clusters_same_result_as_brute_force():
    import random
    from collections import defaultdict
    from urllib.parse import urlsplit
    from seo_auditor import risk
    rnd = random.Random(7)
    vocab = [f"w{n}" for n in range(300)]
    pages = []
    for n in range(60):
        base = vocab[:60] if n % 3 == 0 else rnd.sample(vocab, rnd.randint(30, 120))
        words = frozenset(base[: max(20, len(base) - rnd.randint(0, 3))])
        pages.append(page(f"https://x.com/d/p{n}", main_word_count=len(words) + 50, main_words=words))

    def brute(pgs):
        group = [p for p in pgs if p.indexable and p.main_word_count >= risk.DOORWAY_MIN_WORDS]
        parent = {p.url: p.url for p in group}

        def find(x):
            while parent[x] != x:
                x = parent[x]
            return x
        for i, a in enumerate(group):
            for b in group[i + 1:]:
                if risk.jaccard(a.main_words, b.main_words) >= risk.DOORWAY_MIN_SIMILARITY:
                    parent[find(a.url)] = find(b.url)
        comps = defaultdict(set)
        for p in group:
            comps[find(p.url)].add(p.url)
        return sorted(sorted(c) for c in comps.values() if len(c) >= risk.DOORWAY_MIN_PAGES)
    got = sorted(sorted(p.url for p in c) for _, c in risk.doorway_clusters(pages))
    assert got == brute(pages)
