"""Armado de filas para la planilla y de los CSV completos."""

from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .attacks import POLICY, POLICY_BY_RULE
from .checks import RECOMMENDATIONS
from .models import CrawlResult, Issue
from .platform import limit_for, platform_label
from .rules import default_rules_path
from .state import PreviousState, annotate, issue_key, resolved_rows

MAX_ISSUE_ROWS_IN_SHEET = 5000
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def default_schema_path() -> Path:
    return default_rules_path().parent.parent / "schema" / "sheet_schema.json"


def load_schema(path: str | Path | None = None) -> dict:
    return json.loads(Path(path or default_schema_path()).read_text(encoding="utf-8"))


def new_run_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def count_by_severity(issues: list[Issue]) -> dict[str, int]:
    c = Counter(i.severity for i in issues if i.hat == "white")
    return {s: c.get(s, 0) for s in ("critical", "high", "medium", "low")}


def _row(columns: list[str], values: dict) -> list:
    return ["" if values.get(col) is None else values.get(col) for col in columns]


def _inlink_counts(result: CrawlResult) -> Counter:
    counts: Counter = Counter()
    for p in result.pages.values():
        for link in set(p.links):
            if link in result.pages:
                counts[link] += 1
    return counts


def crawl_rows(result: CrawlResult, columns: list[str], cap: int) -> list[list]:
    """Filas de la pestaña Crawl: una por URL rastreada, hasta `cap`."""
    inlinks = _inlink_counts(result)
    rows = []
    for p in list(result.pages.values())[:cap]:
        rows.append(_row(columns, {
            "url": p.url, "status": p.status, "redirect_to": p.redirect_to, "indexable": p.indexable,
            "title": p.title or "", "meta_description": p.meta_description or "", "h1_count": p.h1_count,
            "canonical": p.canonical or "", "in_sitemap": p.in_sitemap, "inlinks": inlinks.get(p.url, 0),
            "depth": p.depth, "response_ms": p.response_ms, "x_robots_tag": p.x_robots_tag,
        }))
    return rows


def build_tabs(result: CrawlResult, issues: list[Issue], run_id: str, csv_link: str = "",
               schema: dict | None = None, previous: PreviousState | None = None,
               score: float | None = None, delta: float | None = None,
               platforms: dict | None = None) -> dict[str, list[list]]:
    """Devuelve {pestaña: filas} según schema/sheet_schema.json. Sin encabezados."""
    schema = schema or load_schema()
    platforms = platforms or {}
    cols = {t["name"]: t["columns"] for t in schema["tabs"]}
    counts = count_by_severity(issues)
    when = result.finished_at or result.started_at

    cap = schema.get("crawl_row_cap", 10000)
    link_text = csv_link
    if len(result.pages) > cap:
        link_text = f"{csv_link} | Crawl en Sheets: {cap} de {len(result.pages)} URLs".strip(" |")

    summary = {
        "run_id": run_id, "fecha_utc": when, "dominio": result.domain, "modo": result.mode,
        "urls_rastreadas": len(result.pages),
        "criticos": counts["critical"], "altos": counts["high"], "medios": counts["medium"], "bajos": counts["low"],
        "puntaje": "" if score is None else score,
        "delta_puntaje_vs_anterior": "" if delta is None else delta,
        "link_csv_completo": link_text,
        "plataforma": platform_label(platforms, result.platform) if result.platform else "",
    }
    history = {k: summary[k] for k in ("run_id", "fecha_utc", "dominio", "puntaje", "criticos", "altos",
                                        "medios", "bajos", "urls_rastreadas")}

    white = [i for i in issues if i.hat == "white"]
    risk = [i for i in issues if i.hat == "signal"]

    annotated = annotate(white, previous, when)
    issue_rows = [
        _row(cols["Issues"], {
            "run_id": run_id, "regla_id": i.rule_id, "severidad": i.severity, "categoria": i.category,
            "url": i.url, "detalle": i.detail,
            "arreglable_en_plataforma": limit_for(platforms, result.platform, i.rule_id),
            "recomendacion": RECOMMENDATIONS.get(i.rule_id, ""),
            "primera_vez_visto": first_seen, "estado": estado, "issue_key": key,
        })
        for i, key, estado, first_seen in annotated
    ]
    # Un issue ausente solo significa "resuelto" si se pudo medir: con el crawl truncado faltan URLs, y sin
    # respuesta de PageSpeed o Search Console faltan sus datos. En esos casos se conserva como recurrente.
    unmeasured = tuple(p for p, status in (("PERF-", result.perf_status), ("GSC-", result.gsc_status))
                       if status != "ok")
    nothing_crawled = not result.pages
    current_keys = {key for _, key, _, _ in annotated}
    in_iframe = {i.url for i in white if i.rule_id == "ONP-007"}
    for prev in resolved_rows(current_keys, previous):
        # ONP-013 queda absorbido por ONP-007 en la misma página: no se informa como resuelto.
        if prev.get("regla_id") == "ONP-013" and prev.get("url") in in_iframe:
            continue
        row = dict(prev)
        row["run_id"] = run_id
        if result.truncated or nothing_crawled or str(row.get("regla_id", "")).startswith(unmeasured):
            row["estado"] = "recurrente"
        else:
            row["estado"] = "resuelto"
        issue_rows.append(_row(cols["Issues"], row))
    issue_rows = issue_rows[:MAX_ISSUE_ROWS_IN_SHEET]

    risk_rows = [
        _row(cols["Riesgo"], {
            "run_id": run_id, "regla_id": i.rule_id, "nivel_riesgo": i.severity, "url": i.url, "evidencia": i.detail,
            "referencia_politica": POLICY.get(POLICY_BY_RULE.get(i.rule_id, "spam"), POLICY["spam"]),
            "que_hacer": RECOMMENDATIONS.get(i.rule_id, ""),
        })
        for i in risk[:MAX_ISSUE_ROWS_IN_SHEET]
    ]
    tabs = {
        "Resumen": [_row(cols["Resumen"], summary)],
        "Historico": [_row(cols["Historico"], history)],
        "Issues": issue_rows,
        "Riesgo": risk_rows,
        "Crawl": crawl_rows(result, cols["Crawl"], cap),
    }
    if "Dashboard" in cols:
        tabs["Dashboard"] = dashboard_rows(issue_rows, cols["Issues"], cols["Dashboard"], summary, result.perf,
                                           schema.get("severity_weights", {}), result.notes, result.ai_bots)
    if "Rendimiento" in cols:
        tabs["Rendimiento"] = performance_rows(result, cols["Rendimiento"], run_id, when)
    # Si Search Console no respondió, la pestaña NO se toca (se conservan los datos de la última corrida buena).
    if "Search Console" in cols and result.gsc_status == "ok":
        tabs["Search Console"] = gsc_rows(result, cols["Search Console"])
    if "Indexación" in cols and result.gsc_status == "ok" and result.gsc.get("inspection"):
        tabs["Indexación"] = indexacion_rows(result, cols["Indexación"])
    if "Acciones" in cols or "Cambios" in cols:
        from . import actions as _act
        changes = _act.period_changes(result, previous, issues)
        if "Cambios" in cols:
            tabs["Cambios"] = _act.change_rows(changes, cols["Cambios"])
        if "Acciones" in cols:
            tabs["Acciones"] = _act.action_rows(_act.build_actions(result, issues, previous, changes), cols["Acciones"])
    if "Pauta" in cols and result.ads:
        from . import actions as _act2
        tabs["Pauta"] = _act2.pauta_rows(result, cols["Pauta"])
    if "Palabras clave" in cols and result.gsc_status != "no_disponible":
        from . import keywords
        tabs["Palabras clave"] = keywords.tab_rows(result, cols["Palabras clave"])
    return tabs


def dashboard_rows(issue_rows: list[list], issue_cols: list[str], columns: list[str], summary: dict,
                   perf: list[dict], weights: dict, notes: list[str] | None = None,
                   ai_bots: list[dict] | None = None) -> list[list]:
    """Pestaña Dashboard: agregados chicos y completos (la planilla grande se lee solo en muestra)."""
    ix = {c: i for i, c in enumerate(issue_cols)}
    live = [r for r in issue_rows if r[ix["estado"]] != "resuelto"]
    out: list[list] = []

    def add(seccion, clave, valor="", extra="", detalle=""):
        out.append(_row(columns, {"seccion": seccion, "clave": clave, "valor": valor, "extra": extra,
                                  "detalle": detalle}))

    for k in ("fecha_utc", "dominio", "modo", "plataforma", "urls_rastreadas", "puntaje",
              "delta_puntaje_vs_anterior"):
        add("kpi", k, summary.get(k, ""))
    for sev, n in count_sev_rows(live, ix).items():
        add("gravedad", sev, n)
    cats = Counter(r[ix["categoria"]] for r in live)
    for k, n in cats.most_common():
        add("categoria", k, n)
    est = Counter(r[ix["estado"]] for r in issue_rows)
    for k in ("nuevo", "recurrente", "resuelto"):
        add("estado", k, est.get(k, 0))
    rules: dict[str, dict] = {}
    for r in live:
        d = rules.setdefault(r[ix["regla_id"]], {"n": 0, "sev": r[ix["severidad"]], "rec": r[ix["recomendacion"]]})
        d["n"] += 1
    for rid, d in sorted(rules.items(), key=lambda kv: (-weights.get(kv[1]["sev"], 0) * kv[1]["n"], kv[0])):
        add("regla", rid, d["n"], d["sev"], d["rec"])
    pages: dict[str, list] = {}
    for r in live:
        p = pages.setdefault(r[ix["url"]], [0, 0])
        p[0] += weights.get(r[ix["severidad"]], 0)
        p[1] += 1
    for url, (pts, n) in sorted(pages.items(), key=lambda kv: -kv[1][0])[:15]:
        if url:
            add("peor_pagina", url, pts, f"{n} problemas")
    from .alerts import explain_notes
    for nivel, texto in explain_notes(notes or []):
        add("aviso", nivel, "", nivel, texto)
    for b in ai_bots or []:
        add("ia_bot", b["bot"], b["estado"], b["rol"], b["nota"])
    scored = [p for p in perf if p.get("score") is not None and not p.get("error")]
    for p in sorted(scored, key=lambda p: p["score"])[:10]:
        lcp = p.get("lcp_ms")
        add("velocidad", p["url"], p["score"], p.get("strategy", ""), f"LCP {lcp / 1000:.1f} s" if lcp else "")
    return out


def count_sev_rows(rows: list[list], ix: dict) -> dict[str, int]:
    c = Counter(r[ix["severidad"]] for r in rows)
    return {s: c.get(s, 0) for s in ("critical", "high", "medium", "low")}


def performance_rows(result: CrawlResult, columns: list[str], run_id: str, when: str) -> list[list]:
    rows = []
    for r in result.perf:
        field = r.get("field") or {}
        rows.append(_row(columns, {
            "run_id": run_id, "fecha_utc": when, "url": r["url"], "dispositivo": r.get("strategy", ""),
            "puntaje_lab": r.get("score"), "lcp_ms": r.get("lcp_ms"), "cls": r.get("cls"), "tbt_ms": r.get("tbt_ms"),
            "fcp_ms": r.get("fcp_ms"), "ttfb_ms": r.get("ttfb_ms"), "speed_index_ms": r.get("speed_index_ms"),
            "campo_lcp_ms": field.get("lcp_ms"), "campo_inp_ms": field.get("inp_ms"), "campo_cls": field.get("cls"),
            "campo_ttfb_ms": field.get("ttfb_ms"), "error": r.get("error", ""),
        }))
    return rows


def indexacion_rows(result: CrawlResult, columns: list[str]) -> list[list]:
    stamp = result.finished_at or ""
    return [_row(columns, {"url": i["url"], "veredicto": i.get("verdict", ""), "estado": i.get("coverage", ""),
                           "canonical_google": i.get("google_canonical", ""), "canonical_declarado": i.get("user_canonical", ""),
                           "ultimo_rastreo": i.get("last_crawl", ""), "robots": i.get("robots", ""),
                           "indexacion": i.get("indexing", ""), "captura": stamp})
            for i in result.gsc.get("inspection", [])]


def gsc_rows(result: CrawlResult, columns: list[str]) -> list[list]:
    from .urls import canon_key
    crawled = {canon_key(u) for u in result.pages}
    period = f"{result.gsc.get('start', '')} a {result.gsc.get('end', '')}"
    rows = []
    for kind, key in (("pagina", "pages"), ("consulta", "queries"), ("fecha", "dates"), ("dispositivo", "devices"),
                      ("pais", "countries"),
                      ("historia", "history"), ("dispositivo_mes", "device_month"), ("pais_mes", "country_month"),
                      ("consulta_prev", "queries_prev"), ("pagina_prev", "pages_prev"),
                      ("pais_prev", "countries_prev"), ("ia_fecha", "ai_dates"), ("ia_pagina", "ai_pages")):
        for r in result.gsc.get(key, []):
            rows.append(_row(columns, {
                "tipo": kind, "clave": r["key"], "clics": r["clicks"], "impresiones": r["impressions"],
                "ctr": round(r["ctr"], 4), "posicion": round(r.get("position") or 0, 1),
                "en_crawl": (canon_key(r["key"]) in crawled) if kind == "pagina" else "", "periodo": period,
            }))
    # Consultas por banda de posición, por día: clics=Top 3, impresiones=4–10, posición=11–20 (cantidades, no métricas).
    for r in result.gsc.get("rank_days", []):
        rows.append(_row(columns, {"tipo": "rank_dia", "clave": r["key"], "clics": r["top3"], "impresiones": r["top10"],
                                   "ctr": "", "posicion": r["top20"], "en_crawl": "", "periodo": period}))
    # Otras ventanas del tablero: el período va codificado como «días|tipo|desde|hasta».
    for rg in result.gsc.get("ranges", []):
        tag = f"{rg['w']}|{rg['kind']}|{rg['start']}|{rg['end']}"
        for kind, key in (("consulta_r", "queries"), ("pagina_r", "pages"), ("pais_r", "countries")):
            for r in rg.get(key, []):
                rows.append(_row(columns, {"tipo": kind, "clave": r["key"], "clics": r["clicks"],
                                           "impresiones": r["impressions"], "ctr": round(r["ctr"], 4),
                                           "posicion": round(r["position"], 1), "en_crawl": "", "periodo": tag}))
    return rows


def _safe(value) -> str:
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(_FORMULA_PREFIXES) else text


def _write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        for row in rows:
            writer.writerow([_safe(v) for v in row])


def write_local(output_dir: str | Path, result: CrawlResult, issues: list[Issue], run_id: str,
                score: float | None = None, platforms: dict | None = None) -> dict[str, Path]:
    """Escribe pages.csv, issues.csv y summary.json. Devuelve las rutas."""
    out = Path(output_dir) / result.name / run_id
    out.mkdir(parents=True, exist_ok=True)

    inlinks = _inlink_counts(result)

    pages_header = ["url", "status", "redirect_to", "redirect_kind", "indexable", "noindex", "title",
                    "meta_description", "h1_count", "canonical", "in_sitemap", "inlinks", "depth",
                    "response_ms", "content_type", "x_robots_tag", "discovered_from", "error"]
    pages_rows = [
        [p.url, p.status, p.redirect_to, p.redirect_kind, p.indexable, p.noindex, p.title, p.meta_description,
         p.h1_count, p.canonical, p.in_sitemap, inlinks.get(p.url, 0), p.depth, p.response_ms, p.content_type,
         p.x_robots_tag, p.discovered_from, p.error]
        for p in result.pages.values()
    ]
    issues_header = ["rule_id", "severity", "category", "hat", "url", "target", "detail", "issue_key",
                     "arreglable_en_plataforma"]
    issues_rows = [[i.rule_id, i.severity, i.category, i.hat, i.url, i.target, i.detail,
                    issue_key(i.rule_id, i.url, i.target),
                    limit_for(platforms or {}, result.platform, i.rule_id)] for i in issues]

    paths = {"pages": out / "pages.csv", "issues": out / "issues.csv", "summary": out / "summary.json"}
    _write_csv(paths["pages"], pages_header, pages_rows)
    _write_csv(paths["issues"], issues_header, issues_rows)
    counts = count_by_severity(issues)
    paths["summary"].write_text(json.dumps({
        "run_id": run_id, "name": result.name, "domain": result.domain, "mode": result.mode,
        "started_at": result.started_at, "finished_at": result.finished_at,
        "urls_crawled": len(result.pages), "truncated": result.truncated, "platform": result.platform,
        "score": score,
        "issues_by_severity": counts, "risk_signals": sum(1 for i in issues if i.hat == "signal"),
        "robots_url": result.robots_url, "robots_status": result.robots_status,
        "notes": result.notes,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return paths
