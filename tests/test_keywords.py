"""Palabras clave: intención, oportunidades, canibalización y su cableado (sin red)."""

import pytest

from seo_auditor import keywords as kw
from seo_auditor.checks import run_checks
from seo_auditor.gsc import fetch
from seo_auditor.models import CrawlResult, PageRecord
from seo_auditor.report import build_tabs, load_schema
from seo_auditor.rules import load_rules
from seo_auditor.urls import Scope

RULES = load_rules()
BASE = "https://acme.com/"
BRAND = ["acme"]


@pytest.mark.parametrize("text,intent", [
    ("comprar zapatillas running", "transaccional"), ("precio del servicio de seo", "transaccional"),
    ("cuánto cuesta una página web", "transaccional"), ("buy running shoes", "transaccional"),
    ("mejores zapatillas 2026", "comercial"), ("shopify vs woocommerce", "comercial"),
    ("opiniones de acme", "comercial"),
    ("qué es el seo", "informacional"), ("¿Cómo mejorar el posicionamiento?", "informacional"),
    ("how to start a blog", "informacional"), ("guía de keywords", "informacional"),
    ("ferretería cerca de mi", "local"), ("restaurante abierto ahora", "local"),
    ("agencia de marketing córdoba", "transaccional"), ("zapatillas", "sin clasificar"), ("", "sin clasificar"),
    # español rioplatense / comercio local
    ("cotillón mayorista córdoba", "transaccional"), ("envío gratis zapatillas", "transaccional"),
    ("farmacia de turno", "local"), ("dónde queda el correo", "local"),
    ("plantilla de calendario de contenidos", "informacional"),
    ("portabilidad claro", "sin clasificar"),     # ambigua a propósito: sin señal clara no se inventa una intención
])
def test_classify_intents(text, intent):
    assert kw.classify(text)[0] == intent


def test_classify_priority_and_signal():
    assert kw.classify("cómo comprar zapatillas") == ("transaccional", "comprar")     # fuerte gana a informacional
    assert kw.classify("mejor agencia de seo")[0] == "comercial"                       # comercial gana a proveedor débil
    assert kw.classify("acme precios", BRAND) == ("navegacional", "marca: acme")        # la marca gana a todo
    assert kw.classify("Acme  login", BRAND)[0] == "navegacional"
    assert kw.classify("comerciante")[0] == "sin clasificar"                            # no coincide por pedazos de palabra
    assert kw.classify("topografía")[0] == "sin clasificar"                             # 'top' dentro de otra palabra


def test_brand_tokens_from_domain_and_name():
    r = CrawlResult(name="Vic Solutions", domain="https://www.vicsolutions.us/", mode="own")
    assert "vicsolutions" in kw.brand_tokens(r)
    assert kw.brand_tokens(CrawlResult(name="X", domain="https://ab.com/", mode="own")) == []   # marca demasiado corta


def page(path, title, **kw_):
    return PageRecord(url=BASE + path, status=200, is_html=True, title=title, **kw_)


def gsc_result(queries, pairs=(), pages=(), status="ok"):
    r = CrawlResult(name="Acme", domain=BASE, mode="own", gsc_status=status)
    r.pages = {p.url: p for p in pages}
    r.gsc = {"start": "2026-11-01", "end": "2026-11-28", "pages": [],
             "queries": [dict(key=k, clicks=c, impressions=i, ctr=c / i if i else 0, position=pos) for k, c, i, pos in queries],
             "pairs": [dict(query=q, page=pg, clicks=0, impressions=i, position=5.0) for q, pg, i in pairs]}
    return r


def test_page_intent_from_title_and_path():
    assert kw.page_intent(page("", "Acme"))[0] == "portada"
    assert kw.page_intent(page("blog/que-es-el-seo", "Qué es el SEO"))[0] == "informacional"
    assert kw.page_intent(page("servicios/seo", "Servicio de SEO para empresas"))[0] == "transaccional"
    assert kw.page_intent(page("blog/novedades", "Novedades"))[:1] == ("informacional",)       # por ruta /blog/


def test_analyze_findings():
    r = gsc_result([("acme", 50, 60, 1.2), ("seo córdoba", 2, 200, 7.0), ("seo", 0, 90, 28.0),
                    ("precio seo", 1, 150, 3.0), ("zapatos", 0, 5, 9.0)],
                   pages=[page("", "Acme"), page("blog/que-es-el-seo", "Qué es el SEO")])
    by = {q["consulta"]: q for q in kw.analyze(r)["consultas"]}
    assert by["acme"]["hallazgo"] == "marca" and by["acme"]["intencion"] == "navegacional"
    assert by["seo córdoba"]["hallazgo"] == "oportunidad"          # posición 7, 200 impresiones
    assert by["seo"]["hallazgo"] == "lejos"
    assert by["precio seo"]["hallazgo"] == "ctr bajo"              # 150 impresiones, posición 3, CTR 0.7%
    assert by["zapatos"]["hallazgo"] == ""                         # pocas impresiones: ruido, no oportunidad


def test_analyze_summary_counts_pages_and_queries():
    r = gsc_result([("qué es el seo", 1, 100, 8.0)], pages=[page("blog/a", "Cómo hacer SEO"), page("servicios/x", "Precios")])
    res = {s["intencion"]: s for s in kw.analyze(r)["resumen"]}
    assert res["informacional"]["consultas"] == 1 and res["informacional"]["paginas"] == 1
    assert res["transaccional"]["paginas"] == 1 and res["transaccional"]["consultas"] == 0


def issues(r):
    return [(i.rule_id, i.url) for i in run_checks(r, RULES, Scope(BASE)) if i.rule_id.startswith("KW-")]


def test_kw001_cannibalization_and_counterparts():
    pgs = [page("a", "A"), page("b", "B")]
    r = gsc_result([("seo córdoba", 5, 100, 8.0)], pairs=[("seo córdoba", BASE + "a", 60), ("seo córdoba", BASE + "b", 40)], pages=pgs)
    assert issues(r) == [("KW-001", BASE + "a")]
    r = gsc_result([("seo córdoba", 5, 100, 8.0)], pairs=[("seo córdoba", BASE + "a", 90), ("seo córdoba", BASE + "b", 10)], pages=pgs)
    assert issues(r) == []                                         # la segunda tiene 10%: no compite
    r = gsc_result([("seo", 1, 20, 8.0)], pairs=[("seo", BASE + "a", 10), ("seo", BASE + "b", 10)], pages=pgs)
    assert issues(r) == []                                         # muy pocas impresiones para afirmar nada
    r = gsc_result([("seo córdoba", 5, 100, 8.0)], pairs=[("seo córdoba", BASE + "a", 60), ("seo córdoba", BASE + "a/", 40)], pages=pgs)
    assert issues(r) == []                                         # la misma página con y sin barra no es canibalización


def test_kw002_transactional_query_on_informational_page():
    pgs = [page("blog/guia-seo", "Guía completa para entender el SEO"), page("servicios/seo", "Servicio de SEO")]
    r = gsc_result([("precio seo", 3, 80, 5.0)], pairs=[("precio seo", BASE + "blog/guia-seo", 80)], pages=pgs)
    assert issues(r) == [("KW-002", BASE + "blog/guia-seo")]
    r = gsc_result([("precio seo", 3, 80, 5.0)], pairs=[("precio seo", BASE + "servicios/seo", 80)], pages=pgs)
    assert issues(r) == []
    r = gsc_result([("qué es seo", 3, 80, 5.0)], pairs=[("qué es seo", BASE + "blog/guia-seo", 80)], pages=pgs)
    assert issues(r) == []                                         # consulta informativa en página informativa: correcto


def test_no_pairs_no_issues_and_rules_not_in_competitor_mode():
    assert issues(gsc_result([("precio seo", 3, 80, 5.0)])) == []
    r = gsc_result([("seo córdoba", 5, 100, 8.0)], pairs=[("seo córdoba", BASE + "a", 60), ("seo córdoba", BASE + "b", 40)],
                   pages=[page("a", "A"), page("b", "B")])
    r.mode = "competitor"
    assert issues(r) == []


def test_tab_matches_schema_and_is_kept_when_search_console_fails():
    schema = load_schema()
    cols = next(t["columns"] for t in schema["tabs"] if t["name"] == "Palabras clave")
    r = gsc_result([("seo córdoba", 5, 100, 8.0)], pages=[page("", "Acme")])
    tabs = build_tabs(r, [], "R1", schema=schema)
    rows = tabs["Palabras clave"]
    assert rows and all(len(x) == len(cols) for x in rows)
    assert {x[0] for x in rows} == {"resumen", "consulta", "pagina"}
    bad = gsc_result([], status="no_disponible")
    assert "Palabras clave" not in build_tabs(bad, [], "R1", schema=schema)       # se conservan los datos de la última corrida buena


def test_fetch_pairs_failure_is_not_fatal():
    class Svc:
        def searchanalytics(self):
            return self

        def query(self, siteUrl, body):
            if body["dimensions"] == ["query", "page"]:
                raise RuntimeError("boom")
            return type("E", (), {"execute": lambda s: {"rows": [{"keys": ["k"], "clicks": 1, "impressions": 2, "ctr": .5, "position": 3}]}})()
    out = fetch(Svc(), "sc-domain:x.com")
    assert out["pairs"] == [] and out["queries"][0]["key"] == "k"


def test_mismatch_is_visible_in_the_opportunity_table_and_wins_over_generic_opportunity():
    pgs = [page("blog/guia-seo", "Guía completa para entender el SEO")]
    r = gsc_result([("precio seo", 3, 80, 6.0)], pairs=[("precio seo", BASE + "blog/guia-seo", 80)], pages=pgs)
    q = kw.analyze(r)["consultas"][0]
    assert q["hallazgo"] == "intención desalineada" and q["pagina"] == BASE + "blog/guia-seo"
    assert "llamado a la acción" in q["que_hacer"]


def test_brand_is_matched_by_whole_words_not_substrings():
    assert kw.classify("casas de campo", ["casa"])[0] != "navegacional"
    assert kw.classify("casa", ["casa"])[0] == "navegacional"
    assert kw.classify("vic solutions opiniones", ["vicsolutions"])[0] == "navegacional"   # separada por espacios
    assert kw.classify("vicsolutions login", ["vicsolutions"])[0] == "navegacional"


@pytest.mark.parametrize("domain,expected", [
    ("https://blog.casa.com.ar", ["casa"]), ("https://www.vicsolutions.us", ["vicsolutions"]),
    ("https://ejemplo.com", ["ejemplo"]), ("https://tienda.dev", ["tienda"]),
])
def test_brand_token_is_the_registrable_label(domain, expected):
    r = CrawlResult(domain=domain, name="", mode="own")
    assert kw.brand_tokens(r) == expected


def test_page_key_ignores_scheme_and_www():
    assert kw._page_key("http://www.a.com/x/") == kw._page_key("https://a.com/x")


def test_finding_tolerates_missing_numbers():
    assert kw._finding("transaccional", None, None, None) == ("", "")
