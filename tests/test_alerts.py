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
