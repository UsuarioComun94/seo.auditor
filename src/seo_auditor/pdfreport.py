"""Informe PDF de un sitio, a partir del libro (las mismas pestañas que la planilla).

Sirve igual para el modo local (libro.json) que para cualquier libro con la misma forma
{"tabs": {nombre: {"columns": [...], "rows": [[...]]}}}. Usa reportlab, que es Python puro.
"""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.graphics.charts.barcharts import HorizontalBarChart
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .alerts import compare as compare_changes

INK, MUTED, LINE = colors.HexColor("#161a23"), colors.HexColor("#5d6678"), colors.HexColor("#e3e6ec")
ACCENT = colors.HexColor("#2f6df6")
SEV = [("critical", "Críticos", colors.HexColor("#d92d3f")), ("high", "Altos", colors.HexColor("#e8742a")),
       ("medium", "Medios", colors.HexColor("#c99a06")), ("low", "Bajos", colors.HexColor("#5a86c9"))]
SEV_ES = {k: v for k, v, _ in SEV}


def _t(value) -> str:
    """Texto seguro para las fuentes base del PDF (Latin-1): lo que no entra se reemplaza."""
    return str(value if value is not None else "").encode("cp1252", "replace").decode("cp1252")


def _p(text, style) -> Paragraph:
    return Paragraph(escape(_t(text)), style)


def _num(v):
    try:
        return float(str(v).replace(",", "."))
    except ValueError:
        return None


def _rows(book: dict, tab: str) -> list[dict]:
    t = book.get("tabs", {}).get(tab) or {}
    cols = t.get("columns", [])
    return [dict(zip(cols, r + [""] * (len(cols) - len(r)))) for r in t.get("rows", [])]


def _kpi_table(cells: list[tuple[str, str]], styles) -> Table:
    big = ParagraphStyle("big", parent=styles["Normal"], fontSize=20, leading=24, textColor=INK, fontName="Helvetica-Bold")
    bigtxt = ParagraphStyle("bigtxt", parent=big, fontSize=11, leading=24)
    small = ParagraphStyle("small", parent=styles["Normal"], fontSize=8, textColor=MUTED)
    data = [[Paragraph(escape(_t(v)), big if len(str(v)) <= 8 else bigtxt) for _, v in cells], [Paragraph(escape(_t(k)), small) for k, _ in cells]]
    t = Table(data, colWidths=[(A4[0] - 40 * mm) / len(cells)] * len(cells))
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), .5, LINE), ("INNERGRID", (0, 0), (-1, -1), .5, LINE),
                           ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f7f8fa")),
                           ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return t


def _trend(hist: list[dict]) -> Drawing | None:
    pts = [(i, _num(h.get("puntaje"))) for i, h in enumerate(hist)]
    pts = [(i, v) for i, v in pts if v is not None]
    if len(pts) < 2:
        return None
    w, h = A4[0] - 40 * mm, 130
    d = Drawing(w, h)
    lp = LinePlot()
    lp.x, lp.y, lp.width, lp.height = 34, 22, w - 50, h - 40
    lp.data = [pts]
    lp.lines[0].strokeColor, lp.lines[0].strokeWidth = ACCENT, 2
    vs = [v for _, v in pts]
    lo, hi = max(0, min(vs) - 5), min(100, max(vs) + 5)
    if hi - lo < 10:
        hi = lo + 10
    lp.yValueAxis.valueMin, lp.yValueAxis.valueMax = lo, hi
    lp.xValueAxis.valueMin, lp.xValueAxis.valueMax = 0, len(hist) - 1
    lp.xValueAxis.visibleLabels = False
    lp.yValueAxis.labels.fontSize = 7
    lp.yValueAxis.gridStrokeColor = LINE
    lp.yValueAxis.visibleGrid = True
    d.add(lp)
    d.add(String(34, h - 10, "Puntaje por corrida (subir es mejorar)", fontSize=8, fillColor=MUTED))
    return d


def _sev_chart(counts: dict[str, int]) -> Drawing:
    w, h = A4[0] - 40 * mm, 100
    d = Drawing(w, h)
    bc = HorizontalBarChart()
    bc.x, bc.y, bc.width, bc.height = 60, 10, w - 90, h - 20
    bc.data = [[counts.get(k, 0) for k, _, _ in reversed(SEV)]]
    bc.categoryAxis.categoryNames = [n for _, n, _ in reversed(SEV)]
    bc.categoryAxis.labels.fontSize = 8
    top = max(max(counts.values()), 1)
    bc.valueAxis.valueMin, bc.valueAxis.valueMax = 0, top
    bc.valueAxis.valueStep = max(1, -(-top // 5))
    bc.valueAxis.labelTextFormat = "%d"
    bc.valueAxis.labels.fontSize = 7
    bc.bars.strokeColor = None
    bc.barLabelFormat = "%d"
    bc.barLabels.fontSize = 8
    bc.barLabels.nudge = 8
    for i, (_, _, col) in enumerate(reversed(SEV)):
        bc.bars[(0, i)].fillColor = col
    d.add(bc)
    return d


def _table(header: list[str], rows: list[list], widths: list[float], styles, align_right: tuple[int, ...] = ()) -> Table:
    cell = ParagraphStyle("cell", parent=styles["Normal"], fontSize=8, leading=10)
    head = ParagraphStyle("head", parent=cell, textColor=MUTED, fontName="Helvetica-Bold")
    data = [[_p(h, head) for h in header]] + [[_p(c, cell) for c in r] for r in rows]
    t = Table(data, colWidths=widths, repeatRows=1)
    st = [("LINEBELOW", (0, 0), (-1, -1), .4, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
          ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    t.setStyle(TableStyle(st))
    return t


def build_pdf(book: dict, out_path: str | Path, site: str = "", panel: dict | None = None) -> Path:
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=styles["Title"], fontSize=20, alignment=0, textColor=INK, spaceAfter=2)
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], fontSize=12, textColor=INK, spaceBefore=12, spaceAfter=4)
    sub = ParagraphStyle("sub", parent=styles["Normal"], fontSize=9, textColor=MUTED)
    body = ParagraphStyle("body", parent=styles["Normal"], fontSize=9, leading=12)

    resumen = _rows(book, "Resumen")
    if not resumen:
        raise ValueError("el libro no tiene corridas (pestaña Resumen vacía)")
    last = resumen[-1]
    hist = _rows(book, "Historico")
    dash = _rows(book, "Dashboard")
    issues = [r for r in _rows(book, "Issues") if r.get("estado") != "resuelto"]
    resolved = [r for r in _rows(book, "Issues") if r.get("estado") == "resuelto"]
    perf = [r for r in _rows(book, "Rendimiento") if _num(r.get("puntaje_lab")) is not None]
    risk = _rows(book, "Riesgo")

    counts = {k: int(_num(last.get({"critical": "criticos", "high": "altos", "medium": "medios", "low": "bajos"}[k])) or 0)
              for k, _, _ in SEV}
    total = sum(counts.values())
    delta = _num(last.get("delta_puntaje_vs_anterior"))

    story = [_p(f"Informe SEO: {site or last.get('dominio', '')}", h1),
             _p(f"{last.get('dominio', '')} · modo {last.get('modo', '')} · corrida {last.get('fecha_utc', '')} UTC"
                f" · {last.get('plataforma') or 'plataforma no detectada'}", sub), Spacer(1, 8)]
    story.append(_kpi_table([
        ("Puntaje (100 = sin problemas)", f"{_num(last.get('puntaje')) if _num(last.get('puntaje')) is not None else '-'}"),
        ("Cambio vs corrida anterior", "primera corrida" if delta is None else f"{delta:+.1f}"),
        ("URLs rastreadas", str(last.get("urls_rastreadas", ""))),
        ("Hallazgos", str(total)),
        ("Señales de riesgo", str(len(risk)))], styles))

    avisos = [r for r in dash if r.get("seccion") == "aviso"]
    if avisos:
        story += [_p("Avisos de esta auditoría", h2)]
        for r in avisos:
            story.append(_p(("ATENCIÓN: " if r.get("extra") == "importante" else "• ") + r.get("detalle", ""), body))

    ch = compare_changes(book)
    if ch["nivel"] not in ("sin_datos",):
        tag = {"atencion": "Para revisar", "mejor": "Mejoró", "igual": "Sin cambios", "primera": "Primera corrida"}[ch["nivel"]]
        story += [_p(f"Qué cambió desde la corrida anterior: {tag}", h2)] + [_p("• " + m, body) for m in ch["mensajes"]]

    story += [_p("Evolución", h2)]
    trend = _trend(hist)
    story.append(trend if trend else _p("Con la segunda corrida aparece la evolución del puntaje.", body))

    story += [_p("Problemas por gravedad", h2), _sev_chart(counts), Spacer(1, 8)]
    est = {r["clave"]: r["valor"] for r in dash if r.get("seccion") == "estado"}
    if est:
        story.append(_p(f"Estado: {est.get('nuevo', 0)} nuevos, {est.get('recurrente', 0)} recurrentes, "
                        f"{est.get('resuelto', 0)} resueltos desde la corrida anterior.", body))

    rules = [r for r in dash if r.get("seccion") == "regla"]
    if rules:
        story += [_p("Qué arreglar primero", h2),
                  _table(["Regla", "Gravedad", "Cantidad", "Qué hacer"],
                         [[r["clave"], SEV_ES.get(r["extra"], r["extra"]), r["valor"], r.get("detalle") or ""]
                          for r in rules[:15]], [55, 50, 55, A4[0] - 40 * mm - 160], styles)]
    worst = [r for r in dash if r.get("seccion") == "peor_pagina"]
    if worst:
        story += [_p("Páginas con más problemas", h2),
                  _table(["URL", "Puntos de problema", "Detalle"], [[r["clave"], r["valor"], r["extra"]] for r in worst[:10]],
                         [A4[0] - 40 * mm - 150, 80, 70], styles)]

    if perf:
        latest = perf[-1].get("run_id")
        runp = sorted([r for r in perf if r.get("run_id") == latest], key=lambda r: _num(r["puntaje_lab"]))
        story += [_p("Velocidad (móvil, PageSpeed)", h2),
                  _table(["URL", "Puntaje", "LCP", "TBT", "CLS"],
                         [[r["url"], r["puntaje_lab"], f"{(_num(r.get('lcp_ms')) or 0) / 1000:.1f} s",
                           f"{_num(r.get('tbt_ms')) or 0:.0f} ms", r.get("cls", "")] for r in runp[:10]],
                         [A4[0] - 40 * mm - 190, 45, 45, 50, 50], styles)]

    kw = _rows(book, "Palabras clave")
    kw_sum = [r for r in kw if r.get("tipo") == "resumen"]
    _opp = [r for r in kw if r.get("tipo") in ("consulta", "consulta_bing") and r.get("hallazgo") not in ("", "marca", None)]
    # Bing va después de Google en la planilla: se reservan lugares para que también aparezca en el PDF
    kw_opp = [r for r in _opp if r.get("tipo") == "consulta"][:8] + [r for r in _opp if r.get("tipo") == "consulta_bing"][:4]
    if kw_sum or kw_opp:
        head = [_p("Palabras clave e intención", h2),
                _p("La intención se clasifica por palabras (heurística). Las consultas vienen de Search Console y, si está conectado, de Bing.", sub)]
        if kw_sum:
            head.append(_table(["Intención", "Impresiones", "Clics", "Detalle"],
                               [[r.get("consulta"), r.get("impresiones"), r.get("clics"), r.get("hallazgo")] for r in kw_sum],
                               [90, 65, 45, A4[0] - 40 * mm - 200], styles, align_right=(1, 2)))
        story.append(KeepTogether(head))       # el título no queda solo al pie de una página
        if kw_opp:
            story += [_p("Dónde actuar primero", sub),
                      _table(["Consulta", "Fuente", "Impr.", "Pos.", "Hallazgo"],
                             [[r.get("consulta"), "Bing" if r.get("tipo") == "consulta_bing" else "Google", r.get("impresiones"),
                               r.get("posicion"), r.get("hallazgo")] for r in kw_opp[:12]],
                             [A4[0] - 40 * mm - 200, 45, 40, 40, 75], styles, align_right=(2, 3))]
            tips: dict = {}
            for r in kw_opp:
                if r.get("que_hacer"):
                    tips.setdefault(r.get("hallazgo"), r.get("que_hacer"))
            for kind, tip in list(tips.items())[:5]:
                story.append(_p(f"{kind}: {tip}", body))
        story.append(_p("No incluye volumen de búsqueda de palabras nuevas, dificultad ni competencia: eso exige herramientas pagas.", sub))

    story.append(_p("Señales de riesgo", h2))
    if risk:
        groups = (("Posible compromiso o ataque al sitio", "ATK"), ("Zona gris (alternativa segura)", "GRY"),
                  ("Señales clásicas grey/black hat", "RSK"))
        for title, prefix in groups:
            rows = [r for r in risk if str(r.get("regla_id", "")).startswith(prefix)]
            if rows:
                story += [_p(title, sub),
                          _table(["Nivel", "Regla", "URL", "Evidencia"],
                                 [[r.get("nivel_riesgo"), r.get("regla_id"), r.get("url"), r.get("evidencia")] for r in rows[:15]],
                                 [40, 40, 170, A4[0] - 40 * mm - 250], styles)]
                tips = {r.get("regla_id"): r.get("que_hacer") for r in rows if r.get("que_hacer")}
                for rid, tip in sorted(tips.items())[:6]:
                    story.append(_p(f"{rid}: {tip}", body))
        story.append(_p("Esta herramienta no ve enlaces entrantes tóxicos, contenido copiado en otros sitios, acciones manuales ni "
                        "avisos de seguridad de Google: revisalos en Search Console (Enlaces, Acciones manuales, Problemas de seguridad).", sub))
    else:
        story.append(_p("No se detectaron señales en la última corrida.", body))

    if resolved:
        story += [_p(f"Resueltos desde la corrida anterior: {len(resolved)}", body)]
    story += [Spacer(1, 10), _p("Cómo se calcula el puntaje: 100 menos una penalización según la cantidad y gravedad de los "
                                "problemas por página rastreada. Es una estimación para seguir la evolución, no una nota de Google.", sub)]

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(MUTED)
        canvas.drawString(20 * mm, 10 * mm, "seo.auditor")
        canvas.drawRightString(A4[0] - 20 * mm, 10 * mm, f"Página {doc.page}")
        canvas.restoreState()

    SimpleDocTemplate(str(out), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm,
                      bottomMargin=18 * mm, title=f"Informe SEO {site}", author="seo.auditor").build(
        story, onFirstPage=footer, onLaterPages=footer)
    return out
