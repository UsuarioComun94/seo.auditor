from seo_auditor.alerts import compare

HC = ["puntaje"]
IC = ["severidad", "estado"]


def book(scores, issues):
    return {"tabs": {"Historico": {"columns": HC, "rows": [[s] for s in scores]},
                     "Issues": {"columns": IC, "rows": [list(i) for i in issues]}}}


def test_first_run_and_empty():
    assert compare({"tabs": {}})["nivel"] == "sin_datos"
    assert compare(book([50], [("high", "nuevo")]))["nivel"] == "primera"


def test_drop_and_new_criticals_raise_attention():
    r = compare(book([50, 44.5], [("critical", "nuevo"), ("high", "nuevo"), ("low", "recurrente")]))
    assert r["nivel"] == "atencion" and r["delta"] == -5.5 and r["nuevos_criticos"] == 1
    assert any("bajó 5.5" in m for m in r["mensajes"])


def test_small_change_is_calm_and_improvement_is_reported():
    assert compare(book([50, 49], [("low", "recurrente")]))["nivel"] == "igual"
    r = compare(book([40, 47], [("high", "resuelto"), ("low", "recurrente")]))
    assert r["nivel"] == "mejor" and r["resueltos"] == 1


def test_explain_notes_flags_unreliable_js_audits():
    from seo_auditor.alerts import explain_notes
    out = explain_notes(["render_js pedido pero no disponible: no se pudo iniciar Chromium: Error; se usa el HTML crudo",
                         "PageSpeed: PSI: cuota agotada (429); usá una clave PSI_API_KEY", "sitemap no disponible: x (404)", "otra cosa"])
    assert out[0][0] == "importante" and "pueden ser falsos" in out[0][1]
    assert [n for n, _ in out] == ["importante", "info", "info"]
    assert explain_notes([]) == []


def test_attack_signals_raise_attention_even_on_first_run():
    book = {"tabs": {
        "Historico": {"columns": ["puntaje"], "rows": [[80]]},
        "Issues": {"columns": ["estado", "severidad"], "rows": []},
        "Riesgo": {"columns": ["regla_id", "nivel_riesgo"], "rows": [["ATK-001", "critical"], ["RSK-001", "high"], ["GRY-001", "low"]]}}}
    out = compare(book)
    assert out["nivel"] == "atencion" and out["compromiso"] == 1 and "ATK-001" in out["mensajes"][0]
    book["tabs"]["Historico"]["rows"] = [[80], [80]]
    assert compare(book)["nivel"] == "atencion"
    book["tabs"]["Riesgo"]["rows"] = [["GRY-001", "low"]]
    assert compare(book)["nivel"] == "igual"


def test_explain_notes_for_empty_crawl_robots_and_browser_reason():
    from seo_auditor.alerts import explain_notes
    out = dict(explain_notes(["no se rastreó ninguna página: el sitio no respondió o robots.txt lo bloquea"]))
    assert "importante" in out and "no son confiables" in out["importante"]
    out = explain_notes(["robots.txt bloquea todo el sitio a todos los bots; se rastreó igual porque es un sitio propio o autorizado"])
    assert out and "bloquea todo el sitio" in out[0][1]
    out = explain_notes(["render_js pedido pero no disponible: no se pudo iniciar un navegador: chrome: no existe; se usa el HTML crudo"])
    assert "Probar navegador" in out[0][1] and "chrome: no existe" in out[0][1]
