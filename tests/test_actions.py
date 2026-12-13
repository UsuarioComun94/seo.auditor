"""Cambios entre períodos y acciones P0 a P3 por cruce de métricas (sin red)."""

from seo_auditor.actions import action_rows, build_actions, period_changes, ACTION_COLUMNS
from seo_auditor.checks import run_checks
from seo_auditor.models import CrawlResult, Issue, PageRecord
from seo_auditor.rules import load_rules

RULES = load_rules()
B = "https://x.com/"


def _pg(path="", **kw):
    d = dict(url=B + path, status=200, is_html=True, content_type="text/html", title="Un título correcto para la página",
             meta_description="d" * 100, h1_count=1, in_sitemap=True, main_word_count=400, has_og=True, hsts=True)
    d.update(kw)
    return PageRecord(**d)


def _row(key, c, i, pos=5.0):
    return {"key": key, "clicks": c, "impressions": i, "ctr": c / i if i else 0, "position": pos}


def _days(start_day, n, clicks, imps, pos=5.0):
    import datetime as dt
    d0 = dt.date.fromisoformat(start_day)
    return [_row((d0 + dt.timedelta(days=k)).isoformat(), clicks, imps, pos) for k in range(n)]


def _result(pages, gsc=None):
    r = CrawlResult(name="x", domain=B, mode="own", pages={p.url: p for p in pages}, robots_status=200,
                    robots_text="Sitemap: https://x.com/s.xml", robots_url=B + "robots.txt")
    if gsc is not None:
        r.gsc, r.gsc_status = gsc, "ok"
    return r


def _gsc(cur_clicks, prev_clicks, cur_imp=1000, prev_imp=1000, **extra):
    g = {"start": "2026-11-01", "end": "2026-11-28",
         "dates": _days("2026-10-04", 28, prev_clicks, prev_imp) + _days("2026-11-01", 28, cur_clicks, cur_imp),
         "pages": [], "pages_prev": [], "queries": [], "queries_prev": [], "countries": [], "countries_prev": []}
    g.update(extra)
    return g


def test_click_drop_with_stable_impressions_points_to_ctr_and_names_lost_pages():
    pages = [_pg("a", meta_robots="noindex"), _pg("b")]
    g = _gsc(5, 10, pages=[_row(B + "b", 100, 5000)], pages_prev=[_row(B + "a", 200, 5000), _row(B + "b", 90, 5000)])
    res = _result(pages, g)
    ch = {c["metrica"]: c for c in period_changes(res)}
    assert ch["Clics"]["direccion"] == "baja" and ch["Clics"]["variacion"] == "-50.0%"
    assert "CTR" in ch["Clics"]["causa_probable"] and "tiene noindex" in ch["Clics"]["causa_probable"]
    assert ch["Clics"]["certeza"] == "inferencia"


def test_small_numbers_are_not_reported_as_changes():
    assert period_changes(_result([_pg()], _gsc(0, 1))) == []


def test_p0_for_traffic_pages_that_are_broken_and_for_big_drop():
    pages = [_pg(), _pg("rota", status=404)]
    g = _gsc(5, 10, pages=[_row(B + "rota", 40, 900)], pages_prev=[_row(B + "rota", 80, 900)])
    res = _result(pages, g)
    issues = run_checks(res, RULES)
    acts = build_actions(res, issues, None, period_changes(res))
    ids = {a["id"]: a for a in acts}
    assert ids["X-SEO-001"]["prioridad"] == "P0" and "rota" in ids["X-SEO-001"]["urls"] and ids["X-SEO-001"]["certeza"] == "hecho"
    assert ids["X-SEO-000"]["prioridad"] == "P0"
    assert acts[0]["prioridad"] == "P0"


def test_low_ctr_action_uses_top_query_and_title_flags():
    pages = [_pg("p", title="t" * 80)]
    g = _gsc(50, 50, pages=[_row(B + "p", 5, 3000, pos=2.0)], pairs=[{"query": "portabilidad claro", "page": B + "p", "clicks": 3, "impressions": 2000, "position": 2.0}])
    res = _result(pages, g)
    acts = {a["id"].split(":")[0]: a for a in build_actions(res, run_checks(res, RULES), None, [])}
    a = acts["X-SEO-004"]
    assert a["prioridad"] == "P1" and "portabilidad claro" in a["evidencia"] and "ONP-008" in a["hipotesis"]
    assert a["clics_en_juego"] > 0


def test_generic_issue_priority_follows_severity_and_goes_up_with_traffic():
    pages = [_pg(), _pg("s", status=404)]
    res = _result(pages)                         # sin Search Console: queda la prioridad base
    issues = [Issue("ONP-003", B, "low", "onpage", "sin meta"), Issue("TECH-001", B, "high", "technical", "roto")]
    acts = {a["id"]: a for a in build_actions(res, issues)}
    assert acts["R-ONP-003"]["prioridad"] == "P3" and acts["R-TECH-001"]["prioridad"] == "P1"
    res2 = _result(pages, _gsc(10, 10, pages=[_row(B, 100, 1000)]))
    acts2 = {a["id"]: a for a in build_actions(res2, issues)}
    assert acts2["R-ONP-003"]["prioridad"] == "P2"          # la URL afectada concentra todo el tráfico


def test_geo_blocked_bot_and_rows_shape():
    res = _result([_pg()], _gsc(10, 10, ai_dates=[_row("2026-11-05", 12, 300)]))
    issues = [Issue("GEO-001", B + "robots.txt", "low", "geo", "OAI-SearchBot bloqueado")]
    acts = build_actions(res, issues)
    g = [a for a in acts if a["id"] == "X-GEO-001"][0]
    assert g["plataforma"] == "GEO" and g["prioridad"] == "P1"
    rows = action_rows(acts, ACTION_COLUMNS)
    assert all(len(r) == len(ACTION_COLUMNS) for r in rows)
