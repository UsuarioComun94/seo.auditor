"""Auditoría de validación sobre sitios reales (corre en GitHub Actions, que tiene internet).

Uso: python scripts/validacion.py <carpeta_de_trabajo> <sitios.csv>
Imprime un resumen en Markdown: puntaje, avisos, reglas disparadas con ejemplos y matriz de bots de IA,
para revisar a mano cada hallazgo (correcto / falso positivo).
"""
from __future__ import annotations

import csv
import shutil
import sys
from pathlib import Path

from seo_auditor.__main__ import main
from seo_auditor.local import CLIENTES_HEADER, LocalWorkspace


def objs(table: dict) -> list[dict]:
    cols = table.get("columns", [])
    return [dict(zip(cols, list(r) + [""] * (len(cols) - len(r)))) for r in table.get("rows", [])]


def summary(ws: LocalWorkspace, name: str, mode: str) -> str:
    tabs = ws.read_book(name).get("tabs", {})
    dash = objs(tabs.get("Dashboard", {}))
    kpi = {r["clave"]: r["valor"] for r in dash if r["seccion"] == "kpi"}
    out = [f"## {name} ({mode})", "",
           f"- Dominio: {kpi.get('dominio', '?')} · plataforma: {kpi.get('plataforma') or 'no detectada'}",
           f"- URLs rastreadas: {kpi.get('urls_rastreadas', '?')} · **puntaje: {kpi.get('puntaje', '?')}**", ""]
    for r in dash:
        if r["seccion"] == "aviso":
            out.append(f"- AVISO [{r['extra']}]: {r['detalle']}")
    issues = [i for i in objs(tabs.get("Issues", {})) if i.get("estado") != "resuelto"]
    by: dict[str, list[dict]] = {}
    for i in issues:
        by.setdefault(i["regla_id"], []).append(i)
    out += ["", "| Regla | Gravedad | Hallazgos | Ejemplos (url — detalle) |", "|---|---|---|---|"]
    for rid, rows in sorted(by.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        ex = "<br>".join(f"{(r['url'] or '')[:70]} — {(r.get('detalle') or '')[:90]}" for r in rows[:3])
        out.append(f"| {rid} | {rows[0]['severidad']} | {len(rows)} | {ex} |")
    bots = [r for r in dash if r["seccion"] == "ia_bot"]
    if bots:
        out += ["", "Bots de IA: " + ", ".join(f"{r['clave']}={r['valor']}" for r in bots)]
    risk = objs(tabs.get("Riesgo", {}))
    out += ["", f"Filas en Riesgo: {len(risk)}", ""]
    return "\n".join(out)


def navegador_crudo(url: str) -> str:
    """Qué ve un navegador real a distintos tiempos: sirve para saber si el render se cortó antes de tiempo."""
    from playwright.sync_api import sync_playwright
    lines = ["Navegador real:"]
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        page = br.new_page()
        page.goto(url, wait_until="networkidle", timeout=30000)
        for espera in (0, 3000, 6000):
            if espera:
                page.wait_for_timeout(espera - (0 if espera == 3000 else 3000))
            info = page.evaluate("""() => ({t: document.title,
                chars: document.body.innerText.length, words: document.body.innerText.split(/\\s+/).filter(Boolean).length,
                h1: document.querySelectorAll('h1').length, h2: document.querySelectorAll('h2').length,
                roles: document.querySelectorAll('[role=heading]').length, iframes: document.querySelectorAll('iframe').length,
                muestra: document.body.innerText.slice(0, 160).replace(/\\s+/g, ' ')})""")
            lines.append(f"  +{espera // 1000}s: {info}")
        br.close()
    return "\n".join(lines)


def diagnostico(row: dict) -> str:
    """Detalle crudo de un sitio propio para decidir si cada hallazgo es real (títulos, schema, imágenes)."""
    import json
    from collections import defaultdict
    from urllib.parse import urlsplit
    from seo_auditor.config import parse_config
    from seo_auditor.crawler import Crawler
    crawl = {"max_urls": 40, "delay_seconds": float(row.get("delay_seconds") or 0.5), "respect_robots": True,
             "render_js": row.get("render_js", "").upper() == "TRUE"}
    res = Crawler(parse_config({"name": row["nombre"], "domain": row["dominio"], "mode": row["modo"], "crawl": crawl})).run()
    out = [f"### Diagnóstico {row['nombre']}", ""]
    titles = defaultdict(list)
    for u, pg in res.pages.items():
        if pg.is_content_page:
            titles[(pg.title or "").strip()].append(urlsplit(u).path or "/")
    out.append("Títulos repetidos:")
    for t, paths in titles.items():
        if len(paths) > 1:
            out.append(f"- «{t[:60]}»: {', '.join(paths[:6])}")
    first = next(iter(res.pages.values()), None)
    if first:
        types = []
        for raw in first.jsonld:
            try:
                data = json.loads(raw)
            except ValueError:
                types.append("JSON inválido")
                continue
            nodes = data.get("@graph", [data]) if isinstance(data, dict) else data
            types += [str(n.get("@type")) for n in nodes if isinstance(n, dict)]
        out.append(f"Portada: bloques JSON-LD={len(first.jsonld)} tipos={types} H1={first.h1_count} subtítulos={first.subheading_count} palabras={first.main_word_count}")
    imgs = {i["src"][:90] for pg in res.pages.values() for i in pg.images if not i.get("has_alt")}
    out.append("Imágenes sin alt: " + "; ".join(sorted(imgs)[:8]))
    if crawl["render_js"]:
        out.append(navegador_crudo(row["dominio"]))
    out.append("Notas del rastreo: " + " | ".join(res.notes))
    return "\n".join(out) + "\n"


def run(root: Path, sites_csv: Path) -> int:
    shutil.rmtree(root, ignore_errors=True)
    ws = LocalWorkspace(root)
    ws.init()
    rows = list(csv.DictReader(sites_csv.open(encoding="utf-8")))
    with ws.clientes.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(CLIENTES_HEADER)
        for r in rows:
            w.writerow([r.get(c, "") for c in CLIENTES_HEADER])
    code = main(["--panel", "--local-dir", str(root), "--site", "all", "--quiet"])
    print(f"\n# Resultado de validación (código de salida {code})\n")
    for r in rows:
        if ws.book_path(r["nombre"]).exists():
            print(summary(ws, r["nombre"], r["modo"]))
            if r["modo"] != "competitor":
                try:
                    print(diagnostico(r))
                except Exception as exc:  # noqa: BLE001
                    print(f"(diagnóstico falló: {type(exc).__name__}: {exc})\n")
        else:
            print(f"## {r['nombre']}: sin resultados\n")
    return code


if __name__ == "__main__":
    sys.exit(run(Path(sys.argv[1]), Path(sys.argv[2])))
