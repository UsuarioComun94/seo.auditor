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
        else:
            print(f"## {r['nombre']}: sin resultados\n")
    return code


if __name__ == "__main__":
    sys.exit(run(Path(sys.argv[1]), Path(sys.argv[2])))
