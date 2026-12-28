"""Cambios entre períodos y acciones priorizadas (P0 a P3) a partir del CRUCE de métricas.

Sin IA ni red: todo sale de los datos que ya recopila la auditoría (crawl, Search Console, PageSpeed, indexación).
Cada acción dice qué métricas se cruzaron, con qué valores, qué hipótesis plantea y con qué certeza:
  hecho      = dato comprobable en las fuentes
  inferencia = conclusión probable a partir de los datos, sin confirmar
  opinión    = criterio profesional, no comprobable con estos datos

Prioridad:
  P0 = se está perdiendo tráfico o indexación, o hay riesgo de seguridad: actuar en 24-48 h
  P1 = impacto alto y probable: esta semana
  P2 = mejora respaldada por datos: este mes
  P3 = higiene o mejora menor: cuando haya tiempo
"""

from __future__ import annotations

from collections import defaultdict

from .gsc import expected_ctr
from .models import CrawlResult, Issue
from .platform import limit_for, load_platforms
from .urls import canon_key

PRIORITIES = ("P0", "P1", "P2", "P3")
MIN_CLICKS_FOR_CHANGE = 30          # por debajo de esto un cambio porcentual es ruido
CHANGE_THRESHOLD = 0.15             # variación mínima (15%) para informar un cambio
SEVERITY_TO_P = {"critical": "P0", "high": "P1", "medium": "P2", "low": "P3"}

ACTION_COLUMNS = ["prioridad", "plataforma", "titulo", "evidencia", "hipotesis", "certeza", "accion", "medir", "decision",
                  "urls", "clics_en_juego", "id"]
CHANGE_COLUMNS = ["metrica", "actual", "anterior", "variacion", "direccion", "causa_probable", "certeza", "evidencia"]


# ---------------------------------------------------------------- utilidades
def _pct(cur: float, prev: float) -> float | None:
    return None if not prev else (cur - prev) / prev


def _fmt_pct(v: float | None) -> str:
    return "" if v is None else f"{v * 100:+.1f}%"


def _totals(rows: list[dict]) -> dict:
    c = sum(r.get("clicks", 0) for r in rows)
    i = sum(r.get("impressions", 0) for r in rows)
    pos = sum(r.get("position", 0.0) * r.get("impressions", 0) for r in rows)
    return {"clics": c, "impresiones": i, "ctr": (c / i) if i else 0.0, "posicion": (pos / i) if i else 0.0}


def _split_dates(gsc: dict) -> tuple[list[dict], list[dict]]:
    start = gsc.get("start", "")
    dates = sorted(gsc.get("dates", []), key=lambda r: r["key"])
    return [r for r in dates if r["key"] >= start], [r for r in dates if r["key"] < start]


def _by_key(rows: list[dict]) -> dict[str, dict]:
    return {canon_key(r["key"]) if "/" in r["key"] and r["key"].startswith("http") else r["key"]: r for r in rows}


def _crawl_flags(result: CrawlResult, key: str) -> list[str]:
    """Problemas del crawl en una URL que explican una caída de tráfico (hechos)."""
    flags = []
    idx = result.__dict__.get("_canon_idx")
    if idx is None:
        idx = {}
        for pg in result.pages.values():
            idx.setdefault(canon_key(pg.url), pg)
        result.__dict__["_canon_idx"] = idx
    p = idx.get(key)
    if p is not None:
        if p.status >= 400 or p.status == 0:
            flags.append(f"responde {p.status or 'sin respuesta'}")
        elif p.redirect_to:
            flags.append(f"redirige a {p.redirect_to[:80]}")
        elif p.noindex:
            flags.append("tiene noindex")
        elif p.canonical and canon_key(p.canonical) != key:
            flags.append(f"su canonical apunta a {p.canonical[:80]}")
    return flags


def _top_query(result: CrawlResult) -> dict[str, str]:
    best: dict[str, tuple[int, str]] = {}
    for r in result.gsc.get("pairs", []):
        k = canon_key(r["page"])
        if r["impressions"] > best.get(k, (0, ""))[0]:
            best[k] = (r["impressions"], r["query"])
    return {k: v[1] for k, v in best.items()}


# ---------------------------------------------------------------- cambios entre períodos
def period_changes(result: CrawlResult, previous=None, issues: list[Issue] | None = None) -> list[dict]:
    """Compara el período actual de Search Console contra el anterior del mismo largo y propone causas (inferencias)."""
    out: list[dict] = []
    g = result.gsc if result.gsc_status == "ok" else {}
    cur_d, prev_d = _split_dates(g) if g else ([], [])
    if cur_d and prev_d:
        cur, prv = _totals(cur_d), _totals(prev_d)
        d = {k: _pct(cur[k], prv[k]) for k in ("clics", "impresiones", "ctr")}
        dpos = prv["posicion"] - cur["posicion"] if prv["posicion"] else 0.0       # positivo = mejoró
        brand = _brand_split(result)

        def add(metric, a, b, v, cause, evidence, certeza="inferencia", force=False):
            direction = "sube" if (v or 0) > 0 else "baja"
            if v is None or (abs(v) < CHANGE_THRESHOLD and not force):
                return
            out.append({"metrica": metric, "actual": a, "anterior": b, "variacion": _fmt_pct(v), "direccion": direction,
                        "causa_probable": cause, "certeza": certeza, "evidencia": evidence})

        big = max(cur["clics"], prv["clics"]) >= MIN_CLICKS_FOR_CHANGE
        movers = _page_movers(result)
        if big and d["clics"] is not None:
            causes = []
            if d["impresiones"] is not None and abs(d["impresiones"]) >= CHANGE_THRESHOLD and abs((d["ctr"] or 0)) < CHANGE_THRESHOLD:
                causes.append("cambió la visibilidad (impresiones), no el atractivo del resultado (CTR estable): mirar posiciones, estacionalidad y páginas que entraron o salieron")
            elif d["ctr"] is not None and abs(d["ctr"]) >= CHANGE_THRESHOLD and abs(d["impresiones"] or 0) < CHANGE_THRESHOLD:
                causes.append("la visibilidad es similar pero cambió el CTR: títulos y descripciones, funciones de IA que responden en la propia búsqueda, o cambios en la página de resultados")
            elif d["impresiones"] is not None and abs(d["impresiones"]) >= CHANGE_THRESHOLD:
                causes.append("cambiaron a la vez la visibilidad y el CTR: puede haber un cambio de posiciones grande; revisar las páginas que más cambiaron")
            if dpos <= -0.5:
                causes.append(f"la posición media empeoró {abs(dpos):.1f} lugares")
            elif dpos >= 0.5:
                causes.append(f"la posición media mejoró {dpos:.1f} lugares")
            lost = [m for m in movers if m["delta"] < 0][:3]
            if lost and d["clics"] < 0:
                fl = [f"{m['url']} ({m['delta']:+d} clics" + (f"; {', '.join(m['flags'])}" if m["flags"] else "") + ")" for m in lost]
                causes.append("las páginas que más clics perdieron: " + "; ".join(fl))
            add("Clics", cur["clics"], prv["clics"], d["clics"], " | ".join(causes) or "sin causa clara en los datos disponibles",
                f"impresiones {_fmt_pct(d['impresiones'])}, CTR {_fmt_pct(d['ctr'])}, posición {dpos:+.1f}")
        if big:
            add("Impresiones", cur["impresiones"], prv["impresiones"], d["impresiones"],
                "más o menos consultas en las que aparecés; compará con el mismo período del año anterior para descartar estacionalidad",
                f"{len(g.get('queries', []))} consultas en el período")
            add("CTR", f"{cur['ctr'] * 100:.2f}%", f"{prv['ctr'] * 100:.2f}%", d["ctr"],
                "títulos o descripciones menos atractivos, o más respuestas en la propia búsqueda; revisar las páginas con más impresiones",
                f"posición {cur['posicion']:.1f} vs {prv['posicion']:.1f}")
            if abs(dpos) >= 0.5:
                out.append({"metrica": "Posición media", "actual": f"{cur['posicion']:.1f}", "anterior": f"{prv['posicion']:.1f}",
                            "variacion": f"{dpos:+.1f} lugares", "direccion": "sube" if dpos > 0 else "baja",
                            "causa_probable": "una posición media que se mueve de golpe suele venir de entrar o salir consultas de cola larga; mirar las consultas nuevas y las que salieron" if dpos < 0 else "mejoraron posiciones o salieron consultas de cola larga mal posicionadas",
                            "certeza": "inferencia", "evidencia": f"clics {_fmt_pct(d['clics'])}"})
        if brand and big:
            bc, bp, nc, np_ = brand
            vb, vn = _pct(bc, bp), _pct(nc, np_)
            if vn is not None and abs(vn) >= CHANGE_THRESHOLD and (vb is None or abs(vb) < CHANGE_THRESHOLD):
                add("Clics sin marca", nc, np_, vn,
                    "se movió la captación de gente que no te conocía y la de marca se mantuvo: es un tema de posicionamiento SEO, no de demanda de marca",
                    f"marca {_fmt_pct(vb) or 's/d'}")
            elif vb is not None and abs(vb) >= CHANGE_THRESHOLD and (vn is None or abs(vn) < CHANGE_THRESHOLD):
                add("Clics de marca", bc, bp, vb,
                    "cambió la gente que ya te busca por nombre: efecto de campañas, boca a boca o estacionalidad, no del SEO",
                    f"sin marca {_fmt_pct(vn) or 's/d'}")
        ai = g.get("ai_dates", [])
        if ai:
            ai_cur = sum(r["clicks"] for r in ai if r["key"] >= g.get("start", ""))
            ai_prev = sum(r["clicks"] for r in ai if r["key"] < g.get("start", ""))
            if max(ai_cur, ai_prev) >= 10:
                add("Clics desde IA de Google", ai_cur, ai_prev, _pct(ai_cur, ai_prev),
                    "cambió cuánto cita Google tus páginas en AI Overviews o AI Mode; revisar si las páginas citadas siguen indexadas y con respuesta clara",
                    "datos de Search Console, sin posición ni consulta")
        for label, cur_rows, prev_rows in (("Países", g.get("countries", []), g.get("countries_prev", [])),):
            cm, pm = _by_key(cur_rows), _by_key(prev_rows)
            diffs = sorted(((k, cm.get(k, {}).get("clicks", 0) - pm.get(k, {}).get("clicks", 0)) for k in set(cm) | set(pm)),
                           key=lambda kv: abs(kv[1]), reverse=True)
            if diffs and cur["clics"] and abs(diffs[0][1]) >= max(MIN_CLICKS_FOR_CHANGE, 0.3 * abs(cur["clics"] - prv["clics"] or 1)):
                k, v = diffs[0]
                out.append({"metrica": f"Clics en {k.upper()}", "actual": cm.get(k, {}).get("clicks", 0), "anterior": pm.get(k, {}).get("clicks", 0),
                            "variacion": f"{v:+d} clics", "direccion": "sube" if v > 0 else "baja",
                            "causa_probable": "este país explica gran parte del cambio total: mirar campañas, idioma, hreflang o un competidor local",
                            "certeza": "inferencia", "evidencia": f"{label}: mayor diferencia entre países"})
    # Cambio de la salud técnica entre corridas
    if previous is not None and getattr(previous, "rows", None) and issues is not None:
        before = defaultdict(int)
        for row in previous.rows.values():
            before[str(row.get("regla_id", ""))] += 1
        now = defaultdict(int)
        for i in issues:
            if i.hat == "white":
                now[i.rule_id] += 1
        grown = sorted(((r, now[r] - before.get(r, 0)) for r in now if now[r] - before.get(r, 0) >= 3), key=lambda kv: -kv[1])[:3]
        if grown:
            out.append({"metrica": "Problemas técnicos", "actual": sum(now.values()), "anterior": sum(before.values()),
                        "variacion": f"{sum(now.values()) - sum(before.values()):+d}", "direccion": "sube",
                        "causa_probable": "crecieron: " + ", ".join(f"{r} (+{n})" for r, n in grown) + "; suele deberse a un cambio de plantilla, plugin o contenido nuevo sin revisar",
                        "certeza": "inferencia", "evidencia": "comparación contra la corrida anterior"})
    out.extend(paid_changes(result))
    return out


def _brand_split(result: CrawlResult):
    from . import keywords
    brand = keywords.brand_tokens(result)
    g = result.gsc
    if not g.get("queries_prev") or not g.get("queries"):
        return None
    def split(rows):
        b = n = 0
        for r in rows:
            if keywords.classify(r["key"], brand)[0] == "navegacional":
                b += r["clicks"]
            else:
                n += r["clicks"]
        return b, n
    bc, nc = split(g["queries"])
    bp, np_ = split(g["queries_prev"])
    return bc, bp, nc, np_


def _page_movers(result: CrawlResult) -> list[dict]:
    cur, prv = _by_key(result.gsc.get("pages", [])), _by_key(result.gsc.get("pages_prev", []))
    rows = []
    for k in set(cur) | set(prv):
        delta = cur.get(k, {}).get("clicks", 0) - prv.get(k, {}).get("clicks", 0)
        if delta:
            rows.append({"url": (cur.get(k) or prv.get(k))["key"], "delta": int(delta), "flags": _crawl_flags(result, k)})
    rows.sort(key=lambda m: abs(m["delta"]), reverse=True)
    return rows


# ---------------------------------------------------------------- acciones
class _Builder:
    def __init__(self):
        self.items: list[dict] = []

    def add(self, id_, p, platform, title, evidence, hypothesis, certeza, action, measure, decision, urls=(), clicks=0):
        self.items.append({"prioridad": p, "plataforma": platform, "titulo": title, "evidencia": evidence, "hipotesis": hypothesis,
                           "certeza": certeza, "accion": action, "medir": measure, "decision": decision,
                           "urls": " | ".join(list(dict.fromkeys(urls))[:5]), "clics_en_juego": int(clicks), "id": id_})


def _bump(p: str, steps: int) -> str:
    return PRIORITIES[max(0, PRIORITIES.index(p) - steps)]


def build_actions(result: CrawlResult, issues: list[Issue], previous=None, changes: list[dict] | None = None) -> list[dict]:
    """Devuelve las acciones ordenadas por prioridad y por clics en juego."""
    from . import keywords
    b = _Builder()
    g = result.gsc if result.gsc_status == "ok" else {}
    gpages = _by_key(g.get("pages", []))
    ai_pages = _by_key(g.get("ai_pages", []))
    top_q = _top_query(result)
    total_clicks = sum(r["clicks"] for r in gpages.values()) or 0
    by_rule: dict[str, list[Issue]] = defaultdict(list)
    platforms = load_platforms()
    for i in issues:
        if limit_for(platforms, result.platform, i.rule_id):
            continue  # no se proponen acciones que la plataforma no permite hacer
        by_rule[i.rule_id].append(i)

    def clicks_of(url: str) -> int:
        return int(gpages.get(canon_key(url), {}).get("clicks", 0))

    def url_issues(url: str, *rules: str) -> list[str]:
        k = canon_key(url)
        return [r for r in rules if any(canon_key(i.url) == k for i in by_rule.get(r, []))]

    handled: set[str] = set()

    # X1: páginas que reciben clics y están rotas, redirigidas o con noindex (el tráfico se está perdiendo o se va a perder)
    if g:
        broken = []
        for key, r in gpages.items():
            flags = _crawl_flags(result, key)
            if flags and r["clicks"] > 0:
                broken.append((r["clicks"], r["key"], flags[0]))
        broken.sort(reverse=True)
        if broken:
            clicks = sum(c for c, _, _ in broken)
            b.add("X-SEO-001", "P0", "SEO", f"{len(broken)} páginas con tráfico de Google no están sirviendo contenido indexable",
                  f"Search Console: {clicks} clics en el período · crawl: " + "; ".join(f"{u[:70]} {f}" for _, u, f in broken[:3]),
                  "Hecho: estas URLs reciben clics hoy y el crawl muestra que responden con error, redirigen o tienen noindex. Si es un cambio reciente, el tráfico va a caer.",
                  "hecho", "Restaurar cada página (200 e indexable) o redirigir con 301 a la equivalente más cercana; revisar si fue un cambio de plantilla, de URL o de plugin.",
                  "Clics de esas URLs en Search Console a 7 y 28 días; estado en la inspección de URL.",
                  "Si los clics vuelven: cerrar. Si siguen cayendo con la página sana: revisar canonical y contenido duplicado. Si la página no debe existir: 301 a la categoría.",
                  [u for _, u, _ in broken], clicks)
            handled.update({"TECH-001-traffic"})

    # X2: no indexadas según Google × calidad del contenido
    for i in by_rule.get("GSC-004", []):
        why = url_issues(i.url, "ONP-007", "ONP-013", "ONP-014")
        page_clicks = clicks_of(i.url)
        if why:
            b.add(f"X-SEO-002:{canon_key(i.url)[-40:]}", "P1", "SEO", "Página del sitemap no indexada y con contenido flaco o repetido",
                  f"{i.detail} · crawl: {', '.join(why)}",
                  "Inferencia: Google la descubrió pero decidió no indexarla; el contenido casi igual o muy corto es la causa más probable.",
                  "inferencia", "Ampliar el texto con información propia o fusionarla con la página más fuerte (301). Después pedir indexación en Search Console.",
                  "Estado en la inspección de URL a los 14 días.", "Si se indexa: cerrar. Si no: fusionar o sacar del sitemap.", [i.url], page_clicks)
        else:
            b.add(f"X-SEO-002:{canon_key(i.url)[-40:]}", "P1" if i.url in result.pages and result.pages[i.url].depth <= 2 else "P2", "SEO",
                  "Página del sitemap que Google no indexó", i.detail,
                  "Opinión: sin problemas de contenido a la vista, suele faltar enlazado interno o autoridad.",
                  "opinión", "Enlazarla desde 3 páginas fuertes con texto descriptivo y pedir indexación.",
                  "Estado de indexación a los 14 días.", "Si no se indexa: revisar calidad y duplicados.", [i.url], page_clicks)
    handled.update({"GSC-004"})
    for i in by_rule.get("GSC-005", []):
        b.add(f"X-SEO-003:{canon_key(i.url)[-40:]}", "P1", "SEO", "Google eligió otra URL como principal", i.detail,
              "Hecho: el canonical que declarás no coincide con el que Google usa; las señales de la página están divididas.",
              "hecho", "Unificar canonical, redirecciones, sitemap y enlaces internos hacia una sola versión.",
              "Canonical elegido por Google en la inspección de URL a los 14 días.", "Si Google sigue eligiendo otra: consolidar el contenido.",
              [i.url], clicks_of(i.url))
    handled.update({"GSC-005"})

    # X3: CTR bajo para la posición × estado de title y description
    ctr_issues = by_rule.get("GSC-002", [])
    for i in ctr_issues:
        gp = gpages.get(canon_key(i.url), {})
        imp, clicks = gp.get("impressions", 0), gp.get("clicks", 0)
        title_flags = url_issues(i.url, "ONP-002", "ONP-008", "ONP-009", "ONP-010", "ONP-003")
        q = top_q.get(canon_key(i.url), "")
        exp = expected_ctr(gp.get("position", 0)) or 0
        gap = int(max(0, exp * imp - clicks))
        p = "P1" if imp >= 1000 or gap >= 50 else "P2"
        cause = ("Inferencia: el título o la descripción no están ayudando (" + ", ".join(title_flags) + ")." if title_flags
                 else "Inferencia: el snippet no convence o una función de la búsqueda (respuesta con IA, mapa, video) se queda con el clic; el título y la descripción no tienen errores técnicos.")
        b.add(f"X-SEO-004:{canon_key(i.url)[-40:]}", p, "SEO", "Mucha visibilidad y poco clic en la página",
              f"{i.detail}" + (f" · consulta principal: «{q}»" if q else "") + f" · clics que faltan hasta el CTR esperable: ~{gap}",
              cause, "inferencia",
              "Reescribir el title (consulta principal al comienzo, beneficio concreto después) y la meta description (respuesta + llamado a la acción)"
              + (f"; usar «{q}» como eje." if q else "."),
              "CTR de la página a 28 días contra el actual; mismo período del año anterior si hay datos.",
              "Si el CTR sube y las impresiones se mantienen: replicar el formato en páginas similares. Si no cambia: revisar si hay respuesta de IA o funciones que absorben el clic.",
              [i.url], gap)
    handled.update({"GSC-002"})

    # X4: posición 4 a 15 con contenido o estructura débil (una sola acción con las páginas)
    near = []
    for key, gp in gpages.items():
        if 4 <= gp.get("position", 0) <= 15 and gp.get("impressions", 0) >= 200:
            weak = url_issues(key, "ONP-007", "ONP-013", "ONP-004", "ONP-008", "ONP-011", "ONP-016")
            if weak:
                near.append((gp["impressions"], gp, weak, top_q.get(key, "")))
    if near:
        near.sort(key=lambda t: -t[0])
        ex = near[0]
        b.add("X-SEO-005", "P2", "SEO", f"{len(near)} páginas cerca del Top 3 con señales on-page débiles",
              "; ".join(f"{g_['key'][-50:]}: posición {g_['position']:.1f}, {g_['impressions']} impresiones, {', '.join(w)}" + (f", consulta «{q}»" if q else "") for _, g_, w, q in near[:3]),
              "Inferencia: en posición 4 a 15 mejorar el contenido y la estructura suele mover la posición; no es seguro.",
              "inferencia", "Corregir lo marcado en cada página y ampliar la respuesta a su consulta principal (qué, para quién, precio o pasos, preguntas frecuentes).",
              "Posición media de cada página a 28 días.", "Si entra al Top 3: sumar enlaces internos. Si no se mueve: revisar la intención de la búsqueda.",
              [g_["key"] for _, g_, _, _ in near], sum(t[0] for t in near) // 20)

    # X5: velocidad en páginas con impresiones
    perf_rules = [r for r in ("PERF-001", "PERF-002", "PERF-003", "PERF-004", "PERF-005", "PERF-006") if r in by_rule]
    if perf_rules:
        urls = []
        clicks = 0
        near_top = 0
        for r in perf_rules:
            for i in by_rule[r]:
                urls.append(i.url)
        for u in dict.fromkeys(urls):
            gp = gpages.get(canon_key(u), {})
            clicks += gp.get("clicks", 0)
            near_top += 1 if gp and gp.get("position", 99) <= 10 else 0
        sev = max((SEVERITY_TO_P[i.severity] for r in perf_rules for i in by_rule[r]), key=lambda p: -PRIORITIES.index(p))
        p = sev if not clicks else _bump(sev, 1 if near_top else 0)
        b.add("X-SEO-006", p, "SEO", "Velocidad o estabilidad por debajo de lo esperado en páginas de la búsqueda",
              f"{len(set(urls))} páginas con alertas ({', '.join(perf_rules)}) · {clicks} clics en esas páginas · {near_top} están en Top 10",
              "Inferencia: la experiencia de carga es una señal menor de posicionamiento y mayor de conversión; mejora el rendimiento pero rara vez cambia la posición por sí sola.",
              "inferencia", "Optimizar la imagen principal (peso, formato y precarga), reservar espacio a imágenes y anuncios, reducir JavaScript de terceros y activar caché.",
              "LCP, CLS e INP de campo (CrUX) en PageSpeed a 28 días.", "Si pasan a verde: cerrar. Si el rendimiento de laboratorio mejora y el de campo no: esperar 28 días, el dato de campo se actualiza lento.",
              urls, clicks)
        handled.update(perf_rules)

    # X6 / X7: palabras clave
    for i in by_rule.get("KW-001", []):
        b.add(f"X-SEO-007:{i.detail[:40]}", "P2", "SEO", "Dos páginas tuyas compiten por la misma búsqueda",
              i.detail, "Hecho: Search Console muestra la misma consulta repartida entre varias URLs; ninguna se consolida.",
              "hecho", "Elegir la página principal, enlazarla con texto descriptivo desde la otra y diferenciar el contenido o fusionarlas con 301.",
              "Posición y clics de la consulta a 28 días.", "Si una sola página recibe todo y sube: cerrar. Si baja el total: revisar que la fusión no haya perdido contenido.",
              [i.url], 0)
    handled.add("KW-001")
    for i in by_rule.get("KW-002", []):
        b.add(f"X-SEO-008:{i.url[-40:]}", "P2", "SEO", "La página que Google muestra no coincide con la intención de la búsqueda",
              i.detail, "Hecho: la consulta busca comprar o contratar y la página que posiciona es informativa.",
              "hecho", "Llevar la consulta a una página comercial (o agregar un bloque de oferta y llamado a la acción en la informativa).",
              "Conversiones desde esa consulta (GA4 cuando esté conectado) y posición a 28 días.", "Si mejora la conversión: replicar. Si cae el tráfico: volver atrás.",
              [i.url], 0)
    handled.add("KW-002")

    # X8: huérfanas
    for i in by_rule.get("TECH-007", []):
        c = clicks_of(i.url)
        b.add(f"X-SEO-009:{canon_key(i.url)[-40:]}", "P1" if c else "P3", "SEO", "Página sin enlaces internos" + (" que igual recibe tráfico" if c else ""),
              f"{i.detail}" + (f" · {c} clics en el período" if c else ""),
              "Hecho: ninguna página del sitio enlaza a esta URL." + (" Recibe tráfico solo por el sitemap o enlaces externos: es frágil." if c else ""),
              "hecho", "Enlazarla desde el menú o desde 2 o 3 páginas relacionadas.", "Entradas de enlaces internos (columna inlinks del crawl).",
              "Si no debe existir: sacarla del sitemap y redirigirla.", [i.url], c)
    handled.add("TECH-007")

    # G1-G4: GEO
    ai_total = sum(r.get("clicks", 0) for r in g.get("ai_dates", []))
    if "GEO-001" in by_rule:
        blocked = by_rule["GEO-001"][0].detail
        b.add("X-GEO-001", "P1" if ai_total or total_clicks else "P2", "GEO", "robots.txt bloquea a un buscador con IA",
              f"{blocked} · clics desde IA de Google en el período: {ai_total}",
              "Hecho: el bloqueo impide que ese buscador muestre tu sitio con enlace. Inferencia: puede restar visibilidad en esa plataforma. Es una decisión de negocio.",
              "hecho", "Decidir con el cliente si quiere aparecer en esa plataforma; si sí, permitir el bot de búsqueda (no hace falta permitir el de entrenamiento).",
              "Visitas de esa plataforma en GA4 (referrer) cuando se conecte, o muestreo manual mensual de 10 preguntas.",
              "Si se desbloquea: medir 60 días. Si el cliente prefiere no aparecer: dejarlo documentado.", [result.robots_url], 0)
    handled.add("GEO-001")
    if "GEO-002" in by_rule:
        b.add("X-GEO-002", "P1", "GEO", "El texto principal solo existe al ejecutar JavaScript", by_rule["GEO-002"][0].detail,
              "Opinión: no todos los rastreadores de IA ejecutan JavaScript; Google sí, pero con demora. El contenido puede no entrar en las respuestas de otras plataformas.",
              "opinión", "Servir el texto principal en el HTML inicial (renderizado en servidor o generación estática).",
              "Diferencia entre el texto del HTML crudo y el renderizado (crawl).", "Si el texto ya está en el HTML: cerrar.", by_rule["GEO-002"][0].url and [by_rule["GEO-002"][0].url], 0)
    handled.add("GEO-002")
    if ai_pages:
        weak = [(canon_key(k), ap) for k, ap in ai_pages.items() if url_issues(k, "GEO-004", "ONP-007", "ONP-013", "ONP-004", "SCH-002")]
        if weak:
            b.add("X-GEO-003", "P2", "GEO", "Páginas que Google ya muestra con IA y tienen señales débiles",
                  f"{len(weak)} páginas con impresiones de IA y alertas on-page · clics IA: {sum(a['clicks'] for _, a in weak)}",
                  "Inferencia: reforzar páginas que ya son elegidas es más barato que posicionar nuevas.", "inferencia",
                  "Completar autor y fecha de actualización, poner la respuesta directa en el primer párrafo y ordenar con subtítulos.",
                  "Clics e impresiones de IA de esas páginas en Search Console a 28 días.", "Si suben: replicar el formato en páginas parecidas.",
                  [ap["key"] for _, ap in weak], sum(a["clicks"] for _, a in weak))
    for c in changes or []:
        if c["metrica"] == "Clics desde IA de Google" and c["direccion"] == "baja":
            b.add("X-GEO-004", "P1", "GEO", "Cayeron los clics desde las respuestas con IA de Google",
                  f"{c['anterior']} → {c['actual']} ({c['variacion']})", c["causa_probable"], "inferencia",
                  "Revisar que las páginas citadas sigan indexadas y sin cambios de contenido; comprobar GEO-001 y GEO-002.",
                  "Clics de IA a 14 y 28 días.", "Si se recupera: fue variabilidad. Si sigue cayendo: comparar con las páginas que Google cita ahora.",
                  [], int(c["anterior"]) - int(c["actual"]) if str(c["anterior"]).isdigit() and str(c["actual"]).isdigit() else 0)
        if c["metrica"] == "Clics" and c["direccion"] == "baja" and c["variacion"] and float(c["variacion"].strip("%+")) <= -25:
            b.add("X-SEO-000", "P0", "SEO", "Caída fuerte de clics frente al período anterior",
                  f"{c['anterior']} → {c['actual']} ({c['variacion']}) · {c['evidencia']}", c["causa_probable"], "inferencia",
                  "Revisar primero las páginas que más clics perdieron (tabla de Cambios) y descartar: noindex, errores, cambios de URL, bloqueos en robots.txt.",
                  "Clics diarios en Search Console: ¿la caída es un escalón (un cambio puntual) o una pendiente (pérdida de posiciones)?",
                  "Escalón: buscar el cambio de esa fecha. Pendiente: analizar competidores y contenido.", [],
                  int(c["anterior"]) - int(c["actual"]) if str(c["anterior"]).isdigit() and str(c["actual"]).isdigit() else 0)

    if result.ads:
        paid_actions(result, issues, b)

    # Resto de los problemas: una acción por regla, priorizada por severidad y subida si afecta a páginas con tráfico
    for rule_id, items in by_rule.items():
        if rule_id in handled:
            continue
        sample = items[0]
        urls = [i.url for i in items]
        clicks = sum(clicks_of(u) for u in dict.fromkeys(urls))
        base = SEVERITY_TO_P.get(sample.severity, "P3")
        p = _bump(base, 1) if total_clicks and clicks >= 0.2 * total_clicks and base != "P0" else base
        area = "GEO" if sample.category == "geo" else "SEO"
        recs = _recommendation(rule_id)
        traffic = f" · {clicks} clics en esas URLs ({clicks * 100 // max(total_clicks, 1)}% del total)" if clicks else ""
        rule = _rules().get(rule_id)
        what = _TITLE_OVERRIDE.get(rule_id) or (_short_title(rule.description) if rule else rule_id)
        b.add(f"R-{rule_id}", p, area, f"{what} ({rule_id}, {len(set(urls))} URL" + ("s" if len(set(urls)) != 1 else "") + ")",
              f"{sample.detail[:160]}{traffic}",
              "Hecho: detectado por el crawl." + (" Es una señal de compromiso o de riesgo, no una prueba: confirmarla a mano." if sample.hat == "signal" else ""),
              "hecho", recs, "Que la regla deje de aparecer en la próxima auditoría.",
              "Si desaparece: cerrar. Si reaparece: buscar la causa en la plantilla o el plugin.", urls, clicks)
    order = {p: n for n, p in enumerate(PRIORITIES)}
    b.items.sort(key=lambda a: (order[a["prioridad"]], -a["clics_en_juego"], a["id"]))
    return b.items


_TITLE_OVERRIDE = {
    "ONP-015": "Páginas sin etiquetas Open Graph (se ven mal al compartirlas)",
    "ONP-008": "Title demasiado largo o demasiado corto",
    "ONP-009": "Meta description demasiado larga o demasiado corta",
    "PERF-005": "Respuesta del servidor lenta (TTFB)",
    "RSK-001": "Texto oculto por CSS",
    "ATK-003": "Página que redirige a un dominio externo no confiable",
}


def _short_title(description: str) -> str:
    """Primera frase de la descripción de la regla, sin paréntesis cortados a la mitad."""
    t = description.split(":")[0].split(". ")[0].rstrip(".")[:110]
    if t.count("(") > t.count(")"):
        t = t[: t.rindex("(")].rstrip()
    return t


_RULES_CACHE: dict = {}


def _rules() -> dict:
    if not _RULES_CACHE:
        from .rules import load_rules
        _RULES_CACHE.update(load_rules())
    return _RULES_CACHE


def _recommendation(rule_id: str) -> str:
    from .checks import RECOMMENDATIONS
    return RECOMMENDATIONS.get(rule_id, "Revisar el detalle de la regla en la pestaña Issues.")


def action_rows(actions: list[dict], columns: list[str]) -> list[list]:
    return [[a.get(c, "") for c in columns] for a in actions]


def change_rows(changes: list[dict], columns: list[str]) -> list[list]:
    return [[c.get(k, "") for k in columns] for c in changes]


# ---------------------------------------------------------------- pauta (Meta y ChatGPT Ads, solo lectura)
PAUTA_COLUMNS = ["plataforma", "nivel", "id", "nombre", "periodo", "impresiones", "clics", "gasto", "moneda", "conversiones",
                 "tipo_conversion", "valor_conversion", "ctr", "cpc", "cpa", "roas", "frecuencia", "desde", "hasta"]


def _campaigns(rows: list[dict]) -> dict[str, dict]:
    out: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        out[r["id"] or r["name"]].append(r)
    return {k: {"name": v[0]["name"], "conv_type": v[0].get("conv_type", ""), **_ads().summarize(v)} for k, v in out.items()}


def _ads():
    from . import ads
    return ads


def pauta_rows(result: CrawlResult, columns: list[str]) -> list[list]:
    out = []
    for key, d in result.ads.items():
        ccy = d.get("currency", "")
        label = _ads().PLATFORM_LABEL[key]
        for period, rows, a, z in (("actual", d["cur"], d["start"], d["end"]), ("anterior", d["prev"], d["prev_start"], d["prev_end"])):
            ctype = next((r.get("conv_type") for r in rows if r.get("conv_type")), "")
            tot = _ads().summarize(rows)
            groups = [("cuenta", "", "Total", tot, ctype)] + [("campaña", k, c["name"], c, c["conv_type"]) for k, c in _campaigns(rows).items()]
            for level, id_, name, m, ct in groups:
                vals = {"plataforma": label, "nivel": level, "id": id_, "nombre": name, "periodo": period,
                        "impresiones": int(m["impressions"]), "clics": int(m["clicks"]), "gasto": round(m["spend"], 2), "moneda": ccy,
                        "conversiones": round(m["conversions"], 1), "tipo_conversion": ct, "valor_conversion": round(m["value"], 2),
                        "ctr": round(m["ctr"], 4), "cpc": round(m["cpc"], 2), "cpa": round(m["cpa"], 2), "roas": round(m["roas"], 2),
                        "frecuencia": round(m["frequency"], 2), "desde": a, "hasta": z}
                out.append([vals.get(c, "") for c in columns])
    return out


def paid_changes(result: CrawlResult) -> list[dict]:
    out = []
    for key, d in result.ads.items():
        label = _ads().PLATFORM_LABEL[key]
        cur, prv = _ads().summarize(d["cur"]), _ads().summarize(d["prev"])
        if max(cur["clicks"], prv["clicks"]) < 50:
            continue

        def add(metric, a, b, causa, evidence, fmt=lambda v: f"{v:,.2f}"):
            v = _pct(a, b)
            if v is None or abs(v) < CHANGE_THRESHOLD:
                return
            out.append({"metrica": f"{label} · {metric}", "actual": fmt(a), "anterior": fmt(b), "variacion": _fmt_pct(v),
                        "direccion": "sube" if v > 0 else "baja", "causa_probable": causa, "certeza": "inferencia", "evidencia": evidence})
        ccy = d.get("currency", "")
        dsp, dcl = _pct(cur["spend"], prv["spend"]), _pct(cur["clicks"], prv["clicks"])
        add("Gasto", cur["spend"], prv["spend"], "se movió el presupuesto o la entrega; comprobar si fue una decisión o un cambio de puja o de audiencia",
            f"clics {_fmt_pct(dcl)}, moneda {ccy}")
        add("CPC", cur["cpc"], prv["cpc"], "cambió el costo de cada clic: competencia en la subasta, relevancia del anuncio o saturación de la audiencia" if cur["cpc"] > prv["cpc"]
            else "mejoró el costo por clic: mejor relevancia del anuncio o menos competencia", f"CTR {cur['ctr'] * 100:.2f}% vs {prv['ctr'] * 100:.2f}%")
        if min(cur["conversions"], prv["conversions"]) >= 5:
            if cur["cpa"] > prv["cpa"]:
                fatigue = d["platform"] == "meta" and cur["frequency"] >= 3
                cause = ("la frecuencia es alta (" + f"{cur['frequency']:.1f}" + "): fatiga de creatividad o audiencia saturada" if fatigue
                         else "el CTR bajó: la creatividad rinde menos" if cur["ctr"] < prv["ctr"] * 0.85
                         else "el CTR se mantiene y la conversión cayó: mirar la página de destino, el precio o el seguimiento")
            else:
                cause = "mejoró la eficiencia de conversión: identificar qué creatividad o audiencia lo explica antes de escalar"
            add("CPA", cur["cpa"], prv["cpa"], cause, f"conversión por clic {cur['cvr'] * 100:.2f}% vs {prv['cvr'] * 100:.2f}%, frecuencia {cur['frequency']:.1f}")
    return out


def paid_actions(result: CrawlResult, issues: list[Issue], b: "_Builder", gsc_total_clicks: int = 0) -> None:
    perf_alerts = sorted({i.rule_id for i in issues if i.rule_id.startswith("PERF-")})
    for key, d in result.ads.items():
        plat = _ads().PLATFORM_LABEL[key]
        cur, prv = _ads().summarize(d["cur"]), _ads().summarize(d["prev"])
        camps = _campaigns(d["cur"])
        ccy = d.get("currency", "")
        m = lambda v: f"{v:,.2f} {ccy}".strip()
        ctype = next((c["conv_type"] for c in camps.values() if c["conv_type"]), "conversiones")
        if cur["spend"] <= 0:
            continue
        # Sin conversiones registradas: primero la medición
        if cur["conversions"] == 0 and cur["clicks"] >= 50:
            b.add(f"X-PAID-{key}-001", "P0", plat, "Hay gasto y clics pero ninguna conversión registrada: validar la medición antes de tocar la pauta",
                  f"gasto {m(cur['spend'])}, {int(cur['clicks'])} clics, 0 {ctype} en {d['start']} a {d['end']}",
                  "Inferencia: lo más probable es que el seguimiento (Pixel o API de conversiones, o el evento elegido) no esté midiendo; también puede ser que la oferta o la página no convenzan. No se puede distinguir sin probar el evento.",
                  "inferencia", "Probar el evento de conversión de punta a punta (compra o formulario de prueba) y comprobar que llegue a la plataforma, sin duplicarse. No pausar ni escalar hasta entonces.",
                  "Conversiones registradas en la plataforma contra ventas o consultas reales del mismo período.",
                  "Si el evento llega y sigue en cero: problema de oferta o de página de destino. Si no llega: corregir el seguimiento y esperar 7 días de datos.", [], 0)
            continue
        # Clics buenos y conversión pobre: cruce con velocidad y página
        if cur["clicks"] >= 200 and cur["cvr"] < 0.01 and cur["conversions"] > 0:
            speed = f" · el sitio tiene alertas de velocidad ({', '.join(perf_alerts)})" if perf_alerts else ""
            b.add(f"X-PAID-{key}-002", "P1", plat, "Llegan clics pero casi nadie convierte",
                  f"{int(cur['clicks'])} clics, conversión {cur['cvr'] * 100:.2f}%, CTR {cur['ctr'] * 100:.2f}%, CPA {m(cur['cpa'])}{speed}",
                  "Inferencia: el anuncio atrae, la página o la oferta no cierran" + ("; la lentitud del sitio suma a la pérdida de visitas antes de que cargue." if perf_alerts else "."),
                  "inferencia", ("Arreglar primero la velocidad (acciones de rendimiento) y después" if perf_alerts else "Revisar") +
                  " la página de destino: mensaje igual al del anuncio, oferta y llamado a la acción visibles, formulario corto.",
                  "Conversión por clic a 14 días contra la actual.", "Si sube sin cambiar el gasto: escalar de a 20%. Si no cambia: probar otra oferta o página antes de gastar más.", [], 0)
        # CPA empeoró
        if min(cur["conversions"], prv["conversions"]) >= 10 and prv["cpa"] and cur["cpa"] > prv["cpa"] * 1.3:
            fatigue = key == "meta" and cur["frequency"] >= 3
            b.add(f"X-PAID-{key}-003", "P1", plat, "El costo por resultado subió más de 30%",
                  f"CPA {m(prv['cpa'])} → {m(cur['cpa'])}, CTR {prv['ctr'] * 100:.2f}% → {cur['ctr'] * 100:.2f}%, conversión {prv['cvr'] * 100:.2f}% → {cur['cvr'] * 100:.2f}%, frecuencia {cur['frequency']:.1f}",
                  "Inferencia: " + ("frecuencia alta, creatividad o audiencia saturada." if fatigue else
                                    "CTR en baja, la creatividad rinde menos." if cur["ctr"] < prv["ctr"] * 0.85 else
                                    "el CTR se sostiene y la conversión cayó, el problema está después del clic."),
                  "inferencia", "Renovar creatividades (nuevo gancho, no solo nueva imagen) y no tocar la puja ni el presupuesto a la vez." if fatigue or cur["ctr"] < prv["ctr"] * 0.85
                  else "Revisar la página de destino, el precio y el seguimiento antes de cambiar la campaña.",
                  "CPA a 7 y 14 días, una sola variable cambiada.", "Si vuelve al nivel anterior: replicar. Si no: pausar solo el conjunto con peor CPA después de 50 conversiones o 7 días.", [], 0)
        # Escala sin retorno
        if prv["spend"] and cur["spend"] > prv["spend"] * 1.5 and prv["conversions"] and cur["conversions"] < prv["conversions"] * 1.1:
            b.add(f"X-PAID-{key}-004", "P1", plat, "Se aumentó el gasto y las conversiones casi no se movieron",
                  f"gasto {m(prv['spend'])} → {m(cur['spend'])} ({_fmt_pct(_pct(cur['spend'], prv['spend']))}), conversiones {prv['conversions']:.0f} → {cur['conversions']:.0f}",
                  "Inferencia: la campaña llegó a rendimientos decrecientes con esa audiencia o creatividad.", "inferencia",
                  "Volver al presupuesto anterior en los conjuntos que empeoraron y abrir una audiencia o creatividad nueva en vez de subir la misma.",
                  "CPA marginal: (gasto extra) / (conversiones extra).", "Si el CPA marginal supera el máximo tolerable: no escalar esa estructura.", [], 0)
        # Una campaña concentra gasto sin resultados mientras otras convierten
        for cid, c in camps.items():
            if c["spend"] >= 0.2 * cur["spend"] and c["conversions"] == 0 and cur["conversions"] > 0 and c["clicks"] >= 30:
                b.add(f"X-PAID-{key}-005:{cid}", "P1", plat, f"La campaña «{c['name']}» gasta sin convertir mientras el resto sí",
                      f"{m(c['spend'])} ({c['spend'] * 100 / cur['spend']:.0f}% del gasto), {int(c['clicks'])} clics, 0 resultados; el total de la cuenta: {cur['conversions']:.0f}",
                      "Inferencia: puede ser una campaña de otro objetivo (alcance o tráfico) mal comparada, o una que no tiene el evento bien asignado.",
                      "inferencia", "Confirmar su objetivo y evento de optimización; si es de conversión, pausarla o mover su presupuesto a las que convierten.",
                      "Conversiones de esa campaña a 7 días.", "Si el objetivo es otro: dejarla y sacarla de la comparación de CPA.", [], 0)
        # Frecuencia (solo Meta informa frecuencia)
        if key == "meta" and cur["frequency"] >= 3.5:
            b.add("X-PAID-meta-006", "P2", plat, "La frecuencia es alta: la misma gente ve el anuncio muchas veces",
                  f"frecuencia {cur['frequency']:.1f}, CTR {prv['ctr'] * 100:.2f}% → {cur['ctr'] * 100:.2f}%",
                  "Inferencia: desgaste de creatividad o audiencia chica.", "inferencia",
                  "Sumar creatividades nuevas o ampliar la audiencia; excluir a quien ya compró.", "Frecuencia y CTR a 7 días.", "Si el CTR se recupera: seguir rotando cada 2 o 3 semanas.", [], 0)
        # Google: parte de la demanda de búsqueda que se pierde
        if key == "google" and cur["conversions"] > 0:
            if cur["is_lost_budget"] >= 0.30:
                b.add("X-PAID-google-008", "P2", plat, "Las campañas de búsqueda pierden demanda por falta de presupuesto",
                      f"impresiones perdidas por presupuesto {cur['is_lost_budget'] * 100:.0f}% (antes {prv['is_lost_budget'] * 100:.0f}%), CPA {m(cur['cpa'])}",
                      "Hecho: Google informa qué parte de las búsquedas elegibles no mostró el anuncio por el tope diario. Inferencia: si el CPA está por debajo del máximo tolerable, el tope corta ventas rentables.",
                      "inferencia", "Si el CPA está dentro de tu máximo: subir el presupuesto de las campañas que más pierden, de a un 20% por vez. Si no: bajar pujas o pausar términos caros en vez de subir presupuesto.",
                      "Impresiones perdidas por presupuesto y CPA a 7 días.", "Si el CPA se mantiene: seguir subiendo. Si sube más de 30%: volver al presupuesto anterior.", [], 0)
            if cur["is_lost_rank"] >= 0.40:
                b.add("X-PAID-google-009", "P2", plat, "Se pierde mucha demanda por ranking del anuncio",
                      f"impresiones perdidas por ranking {cur['is_lost_rank'] * 100:.0f}% (antes {prv['is_lost_rank'] * 100:.0f}%), CTR {cur['ctr'] * 100:.2f}%",
                      "Inferencia: el anuncio compite con puja o calidad (relevancia anuncio–palabra–página) más baja que la de otros. Revisar también la velocidad y coherencia de la página de destino.",
                      "inferencia", "Mejorar relevancia: títulos con la palabra clave, página de destino que responda a esa búsqueda y alertas de velocidad resueltas; recién después evaluar subir la puja.",
                      "Impresiones perdidas por ranking y CTR a 14 días.", "Si baja el porcentaje perdido: mantener. Si no cambia: revisar términos de búsqueda y negativas.", [], 0)
        # ROAS sin margen
        if cur["roas"]:
            b.add(f"X-PAID-{key}-007", "P2", plat, "Hay ROAS, pero no alcanza para saber si es rentable",
                  f"ROAS {cur['roas']:.2f} sobre {m(cur['spend'])} de gasto",
                  "Opinión: un ROAS solo es bueno o malo frente al margen del producto y a los costos fijos; sin ese dato se puede pausar algo rentable o escalar algo que pierde plata.",
                  "opinión", "Definir el margen bruto y el ROAS de equilibrio (1 / margen) y cargarlo como criterio de decisión.",
                  "ROAS contra ROAS de equilibrio.", "Si el ROAS supera el de equilibrio con margen para costos: escalar. Si no: optimizar oferta o pausar.", [], 0)
