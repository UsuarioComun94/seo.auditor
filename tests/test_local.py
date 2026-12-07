"""Modo local: carpeta de trabajo en vez de Google, estado entre corridas y PDF."""

import csv

from test_panel import HEADER

from seo_auditor import __main__ as cli
from seo_auditor.local import LocalWorkspace, safe_name
from seo_auditor.pdfreport import build_pdf


def _clientes(ws, base):
    ws.init()
    header = [h for h in HEADER if h != "spreadsheet_id"]
    row = {"nombre": "Uno", "dominio": base, "modo": "own", "delay_seconds": "0", "max_urls": "30", "activo": "TRUE",
           "pagespeed": "FALSE"}
    with ws.clientes.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerow([row.get(h, "") for h in header])


def test_safe_name_blocks_path_tricks():
    assert "/" not in safe_name("../../etc/passwd") and not safe_name("../x").startswith(".")
    assert safe_name("  ") == "sitio"


def test_local_panel_run_keeps_state_and_builds_pdf(monkeypatch, fixture_server, tmp_path, capsys):
    base = fixture_server.origin + "/seo.auditor/"
    ws = LocalWorkspace(tmp_path / "SEO")
    _clientes(ws, base)
    monkeypatch.setattr(cli, "is_public_host", lambda h: True)
    args = ["--panel", "--local-dir", str(ws.root)]

    assert cli.main(args) == 0
    book = ws.read_book("Uno")["tabs"]
    assert len(book["Resumen"]["rows"]) == 1 and len(book["Dashboard"]["rows"]) > 5
    states = {r[book["Issues"]["columns"].index("estado")] for r in book["Issues"]["rows"]}
    assert states == {"nuevo"}
    assert {r[0] for r in ws.read_panel()["Comparativa"]["rows"]} == {"Uno"}

    assert cli.main(args) == 0                                   # segunda corrida: ahora son recurrentes
    book = ws.read_book("Uno")["tabs"]
    assert len(book["Historico"]["rows"]) == 2
    states = {r[book["Issues"]["columns"].index("estado")] for r in book["Issues"]["rows"]}
    assert states == {"recurrente"}

    pdf = tmp_path / "x.pdf"
    assert cli.main(["--pdf", "Uno", "--local-dir", str(ws.root), "--out", str(pdf)]) == 0
    assert pdf.read_bytes()[:5] == b"%PDF-" and pdf.stat().st_size > 3000


def test_pdf_without_audit_fails_cleanly(tmp_path, capsys):
    assert cli.main(["--pdf", "Nadie", "--local-dir", str(tmp_path / "W")]) == 2


def test_pdf_handles_odd_characters_and_single_run(tmp_path):
    book = {"tabs": {"Resumen": {"columns": ["run_id", "fecha_utc", "dominio", "modo", "urls_rastreadas", "criticos", "altos",
                                             "medios", "bajos", "puntaje", "delta_puntaje_vs_anterior", "plataforma"],
                                 "rows": [["r", "2026-01-01T00:00:00Z", "https://x.test/", "own", 1, 0, 1, 0, 0, 80, "", "Ñandú → 日本"]]}}}
    out = build_pdf(book, tmp_path / "a" / "b.pdf", site="x<&>")
    assert out.exists()


def test_pdf_includes_keywords_section(tmp_path):
    cols = ["tipo", "consulta", "intencion", "senal", "clics", "impresiones", "ctr", "posicion", "pagina", "hallazgo", "que_hacer", "periodo"]
    book = {"tabs": {
        "Resumen": {"columns": ["run_id", "fecha_utc", "dominio", "modo", "urls_rastreadas", "criticos", "altos", "medios", "bajos",
                                "puntaje", "delta_puntaje_vs_anterior", "plataforma"],
                    "rows": [["r", "2026-01-01T00:00:00Z", "https://x.test/", "own", 1, 0, 1, 0, 0, 80, "", "WordPress"]]},
        "Palabras clave": {"columns": cols, "rows": [
            ["resumen", "transaccional", "transaccional", "", 5, 200, "", 7.0, "", "2 consultas · 1 páginas del sitio", "", "x"],
            ["consulta", "cotizar seo córdoba", "transaccional", "cotizar", 1, 120, 0.01, 6.5, "", "oportunidad", "Reforzá el title", "x"],
            ["consulta_bing", "qué es el seo", "informacional", "qué es", 0, 50, 0, 20.0, "", "lejos", "Creá una página", "x"]]}}}
    out = build_pdf(book, tmp_path / "k.pdf", site="x")
    text = ""
    try:
        from pypdf import PdfReader
        text = " ".join(p.extract_text() for p in PdfReader(str(out)).pages)
    except ImportError:
        import subprocess
        text = subprocess.run(["pdftotext", str(out), "-"], capture_output=True, text=True).stdout
    assert "Palabras clave" in text and "cotizar seo" in text and "Bing" in text
