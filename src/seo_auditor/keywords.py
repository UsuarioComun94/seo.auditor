"""Palabras clave: clasificación de intención y oportunidades a partir de datos reales (sin APIs de pago).

De dónde sale cada dato:
- Consultas reales (clics, impresiones, CTR, posición): Search Console de tu propio sitio. Es lo único gratuito y
  oficial que dice por qué palabras te ven en Google. No hay volumen de búsqueda de palabras que todavía no te traen
  impresiones: eso lo dan herramientas pagas o el Planificador de Google Ads.
- Intención de cada consulta y de cada página: reglas por palabras (español e inglés). Es una heurística transparente:
  cada clasificación muestra la señal que la disparó. Sirve para ordenar y detectar desajustes, no es verdad absoluta.
- Qué página responde a cada consulta: Search Console (consulta + página).

Qué NO hace: no inventa volúmenes, no sugiere palabras que no estén en tus datos y no mide dificultad.
"""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlsplit

from .models import CrawlResult, PageRecord

INTENTS = ("navegacional", "local", "transaccional", "comercial", "informacional", "sin clasificar")

OPPORTUNITY_MIN_IMPRESSIONS = 20     # consulta en posiciones 4-15 con al menos estas impresiones en 28 días
FAR_MIN_IMPRESSIONS = 40             # posición > 15
LOW_CTR_MIN_IMPRESSIONS = 100
CANNIBAL_MIN_TOTAL = 30              # impresiones totales de la consulta
CANNIBAL_SECOND_SHARE = 0.25         # la segunda página tiene al menos este % de las impresiones
CANNIBAL_SECOND_MIN = 10
MISMATCH_MIN_IMPRESSIONS = 30
MAX_QUERY_ROWS = 300
MAX_PAGE_ROWS = 150

NAVIGATIONAL = ["login", "iniciar sesion", "ingresar", "sitio oficial", "pagina oficial", "web oficial", "mi cuenta"]
LOCAL = ["cerca de mi", "cerca mio", "cerca de aqui", "near me", "abierto ahora", "horario", "horarios",
         "direccion", "telefono", "como llegar", "mapa de", "open now", "opening hours", "de turno", "donde queda",
         "donde esta el", "24 horas", "sucursal", "sucursales"]
TRANSACTIONAL_STRONG = [
    "comprar", "compra", "compro", "precio", "precios", "cotizacion", "cotizar", "presupuesto", "contratar",
    "contratacion", "oferta", "ofertas", "descuento", "descuentos", "promocion", "promociones", "barato", "barata",
    "baratos", "tarifa", "tarifas", "cuanto cuesta", "cuanto sale", "costo", "costos", "alquilar", "alquiler",
    "reservar", "pedir", "mayorista", "mayoristas", "envio gratis", "envios a", "a domicilio", "cuotas",
    "delivery", "buy", "price", "prices", "pricing", "cost", "quote", "hire", "order", "cheap", "discount",
]
COMMERCIAL = ["mejor", "mejores", "top", "vs", "versus", "comparacion", "comparativa", "comparar", "alternativa",
              "alternativas", "opinion", "opiniones", "resena", "resenas", "review", "reviews", "recomendado",
              "recomendados", "ranking", "best", "compare", "comparison", "alternatives"]
TRANSACTIONAL_WEAK = ["servicio de", "servicios de", "agencia", "agencias", "empresa de", "empresas de", "consultora",
                      "consultoria", "tienda", "venta de", "freelance", "estudio de", "service", "services", "agency",
                      "company", "shop", "store"]
INFORMATIONAL = ["que es", "que son", "como", "por que", "porque", "para que", "cuando", "cual es", "cuales son",
                 "donde", "guia", "tutorial", "ejemplo", "ejemplos", "significado", "definicion", "ideas", "tips",
                 "consejos", "pasos", "diferencia", "diferencias", "plantilla", "plantillas", "template", "templates", "tipos de", "ventajas", "beneficios", "what is",
                 "how to", "how", "why", "guide", "meaning", "examples", "difference"]

PAGE_PATH_HINTS = {"informacional": ("blog", "guia", "guias", "tutorial", "noticias", "articulos", "recursos", "faq",
                                     "preguntas-frecuentes"),
                   "transaccional": ("tienda", "shop", "producto", "productos", "servicios", "servicio", "precios",
                                     "contacto", "cotizar", "comprar", "planes")}

RECOMMENDATIONS = {
    "KW-001": "Varias páginas tuyas compiten por la misma búsqueda y se reparten las impresiones. Elegí una como principal, fusioná o redirigí las demás, y enlazá a la principal con el texto de la búsqueda.",
    "KW-002": "La gente busca para comprar o contratar y Google le muestra una página que explica (blog o guía). Agregá a esa página un llamado a la acción claro y enlace a la página de servicio, o creá una página específica para esa búsqueda.",
}


def fold(text: str) -> str:
    """Minúsculas, sin acentos ni signos: 'Cómo comprar?' -> 'como comprar'."""
    text = unicodedata.normalize("NFKD", (text or "").lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9ñ]+", " ", text).strip()


def _find(text: str, terms: list[str]) -> str:
    padded = f" {text} "
    for t in terms:
        if f" {t} " in padded:
            return t
    return ""


def classify(text: str, brand: list[str] | None = None) -> tuple[str, str]:
    """(intención, señal). Prioridad: navegacional > local > transaccional fuerte > comercial > proveedor > informacional."""
    t = fold(text)
    if not t:
        return "sin clasificar", ""
    words = t.split()
    # La marca cuenta si es una palabra entera o varias palabras seguidas que la forman («vic solutions»), no una subcadena
    # («casas de campo» no es la marca «casa»).
    joined = {"".join(words[i:i + n]) for n in (1, 2, 3) for i in range(len(words) - n + 1)}
    for b in brand or []:
        if b and b in joined:
            return "navegacional", f"marca: {b}"
    for terms, intent in ((NAVIGATIONAL, "navegacional"), (LOCAL, "local"), (TRANSACTIONAL_STRONG, "transaccional"),
                          (COMMERCIAL, "comercial"), (TRANSACTIONAL_WEAK, "transaccional"),
                          (INFORMATIONAL, "informacional")):
        hit = _find(t, terms)
        if hit:
            return intent, hit
    return "sin clasificar", ""


_GENERIC_SUFFIXES = {"com", "net", "org", "dev", "app", "io", "info", "biz", "site", "online", "store", "shop", "xyz",
                     "tech", "edu", "gov", "gob", "mil"}


def brand_tokens(result: CrawlResult) -> list[str]:
    """Marca = etiqueta del dominio (sin www ni TLD) y el nombre del cliente sin espacios, mínimo 4 letras."""
    host = (urlsplit(result.domain if "//" in result.domain else "//" + result.domain).hostname or "").lower()
    labels = [x for x in host.split(".") if x and x != "www"]
    # Se descartan el TLD y los sufijos genéricos finales (com.ar, co.uk) y se toma la etiqueta que queda más a la derecha:
    # en blog.casa.com.ar la marca es «casa», no «blog».
    while len(labels) > 1 and (len(labels[-1]) == 2 or labels[-1] in _GENERIC_SUFFIXES):
        labels.pop()
    out = []
    if labels:
        out.append(fold(labels[-1]).replace(" ", ""))
    out.append(fold(result.name).replace(" ", ""))
    return [b for b in dict.fromkeys(out) if len(b) >= 4]


def page_intent(p: PageRecord) -> tuple[str, str]:
    """Intención que cubre una página según su title y su ruta (sin marca: una página no es 'navegacional')."""
    path = urlsplit(p.url).path.strip("/")
    if not path:
        return "portada", ""
    intent, sign = classify(f"{p.title} {path.replace('-', ' ').replace('/', ' ')}")
    if intent == "sin clasificar":
        first = fold(path.split("/")[0]).replace(" ", "-")
        for it, hints in PAGE_PATH_HINTS.items():
            if first in hints:
                return it, f"ruta: /{first}/"
    return intent, sign


def _crawled(result: CrawlResult) -> dict[str, PageRecord]:
    return {_page_key(u): p for u, p in result.pages.items() if p.is_content_page}


def _page_key(url: str) -> str:
    """Clave de página para esta comparación: /a y /a/ son la misma página (eso es otro problema, el de URLs duplicadas)."""
    from .urls import canon_key
    parts = urlsplit(canon_key(url))
    host = parts.netloc[4:] if parts.netloc.startswith("www.") else parts.netloc     # http/https y www son el mismo sitio
    path = parts.path.rstrip("/") or "/"
    return f"{host}{path}" + (f"?{parts.query}" if parts.query else "")


def _pairs_by_query(result: CrawlResult) -> dict[str, list[dict]]:
    """{consulta: [páginas ordenadas por impresiones]}; la misma página con y sin barra final se suma una sola vez."""
    merged: dict[tuple[str, str], dict] = {}
    for r in result.gsc.get("pairs", []):
        slot = merged.setdefault((r["query"], _page_key(r["page"])), {"query": r["query"], "page": r["page"],
                                                                      "clicks": 0, "impressions": 0, "position": r["position"]})
        slot["clicks"] += r["clicks"]
        slot["impressions"] += r["impressions"]
    by: dict[str, list[dict]] = {}
    for (query, _), row in merged.items():
        by.setdefault(query, []).append(row)
    for rows in by.values():
        rows.sort(key=lambda r: -r["impressions"])
    return by


def _finding(intent: str, imp: int, pos: float, ctr: float) -> tuple[str, str]:
    """Hallazgo de una consulta según su intención, impresiones, posición y CTR."""
    from .gsc import expected_ctr
    imp, pos, ctr = int(imp or 0), float(pos or 0), float(ctr or 0)
    if intent == "navegacional":
        return "marca", "Búsquedas de tu marca: deberías estar primero. Si no, revisá el title de la portada."
    if imp >= LOW_CTR_MIN_IMPRESSIONS and 0 < pos <= 10 and ctr < expected_ctr(pos) / 2:
        return "ctr bajo", "Te ven pero no te eligen: reescribí el title y la meta description con esta búsqueda y un beneficio concreto."
    if 4 <= pos <= 15 and imp >= OPPORTUNITY_MIN_IMPRESSIONS:
        return "oportunidad", "Estás cerca de la primera página: reforzá title y H1 con esta búsqueda, ampliá el contenido y enlazá hacia la página desde otras."
    if pos > 15 and imp >= FAR_MIN_IMPRESSIONS:
        return "lejos", "Google te relaciona pero estás lejos: creá o ampliá una página dedicada a esta búsqueda."
    return "", ""


def analyze(result: CrawlResult) -> dict:
    """Devuelve {'consultas': [...], 'paginas': [...], 'resumen': [...]} listo para la pestaña y el panel."""
    brand = brand_tokens(result)
    crawled = _crawled(result)
    pairs = _pairs_by_query(result)
    queries = []
    for r in result.gsc.get("queries", []):
        intent, sign = classify(r["key"], brand)
        imp, pos = r["impressions"], r["position"]
        top = (pairs.get(r["key"]) or [None])[0]
        page = top["page"] if top else ""
        finding, action = _finding(intent, imp, pos, r["ctr"])
        ps = pairs.get(r["key"], [])
        total = sum(x["impressions"] for x in ps)
        if len(ps) >= 2 and total >= CANNIBAL_MIN_TOTAL:
            second = ps[1]
            if second["impressions"] >= CANNIBAL_SECOND_MIN and second["impressions"] / total >= CANNIBAL_SECOND_SHARE:
                finding, action = "canibalización", RECOMMENDATIONS["KW-001"]
                page = f"{ps[0]['page']} | {second['page']}"
        sign_mismatch = ""
        if finding != "canibalización" and intent == "transaccional" and imp >= MISMATCH_MIN_IMPRESSIONS and page:
            landing = crawled.get(_page_key(page))
            if landing is not None:
                page_kind, page_sign = page_intent(landing)
                if page_kind == "informacional":
                    finding, action, sign_mismatch = "intención desalineada", RECOMMENDATIONS["KW-002"], page_sign
        queries.append({"consulta": r["key"], "intencion": intent, "senal": sign, "clics": r["clicks"], "impresiones": imp,
                        "ctr": round(r["ctr"], 4), "posicion": round(pos, 1), "pagina": page, "hallazgo": finding,
                        "que_hacer": action, "_sign": sign_mismatch})
    prio = {"canibalización": 0, "intención desalineada": 1, "oportunidad": 2, "ctr bajo": 3, "lejos": 4, "": 5, "marca": 6}
    queries.sort(key=lambda q: (prio.get(q["hallazgo"], 4), -q["impresiones"]))
    pages = []
    for key, p in crawled.items():
        if p.indexable:
            intent, sign = page_intent(p)
            pages.append({"consulta": p.title or "(sin title)", "intencion": intent, "senal": sign, "pagina": p.url})
    summary = []
    for intent in INTENTS:
        qs = [q for q in queries if q["intencion"] == intent]
        n_pages = sum(1 for x in pages if x["intencion"] == intent)
        imp = sum(q["impresiones"] for q in qs)
        clicks = sum(q["clics"] for q in qs)
        pos = sum(q["posicion"] * q["impresiones"] for q in qs) / imp if imp else 0
        if qs or n_pages:
            summary.append({"intencion": intent, "consultas": len(qs), "clics": clicks, "impresiones": imp,
                            "posicion": round(pos, 1), "paginas": n_pages})
    return {"consultas": queries[:MAX_QUERY_ROWS], "paginas": pages[:MAX_PAGE_ROWS], "resumen": summary,
            "_all": queries}


def analyze_bing(result: CrawlResult) -> list[dict]:
    """Consultas de Bing Webmaster clasificadas igual que las de Search Console (sin página: Bing no la entrega acá)."""
    brand = brand_tokens(result)
    out = []
    for r in result.bing.get("queries", []):
        intent, sign = classify(r["key"], brand)
        finding, action = _finding(intent, r["impressions"], r["position"], r["ctr"])
        out.append({"consulta": r["key"], "intencion": intent, "senal": sign, "clics": r["clicks"],
                    "impresiones": r["impressions"], "ctr": r["ctr"], "posicion": r["position"], "pagina": "",
                    "hallazgo": finding, "que_hacer": action.replace("Google", "Bing")})
    prio = {"oportunidad": 0, "ctr bajo": 1, "lejos": 2, "": 3, "marca": 4}
    out.sort(key=lambda q: (prio.get(q["hallazgo"], 3), -q["impresiones"]))
    return out


def keyword_signals(em, result: CrawlResult, pages: dict) -> None:
    """KW-001 (canibalización) y KW-002 (intención desalineada). Solo con consultas+páginas de Search Console."""
    if not result.gsc.get("pairs"):
        return
    for q in analyze(result)["_all"]:
        if q["hallazgo"] == "canibalización":
            em.add("KW-001", q["pagina"].split(" | ")[0], f"«{q['consulta']}»: {q['pagina']}")
        elif q["hallazgo"] == "intención desalineada":
            em.add("KW-002", q["pagina"], f"«{q['consulta']}» ({q['impresiones']} impresiones) llega a una página "
                   f"informativa ({q['_sign']})")


def tab_rows(result: CrawlResult, columns: list[str]) -> list[list]:
    """Filas de la pestaña «Palabras clave»: resumen por intención, consultas reales y páginas del sitio."""
    data = analyze(result)
    period = f"{result.gsc.get('start', '')} a {result.gsc.get('end', '')}" if result.gsc else ""
    rows = []

    def row(**kw):
        rows.append([kw.get(c, "") for c in columns])
    for s in data["resumen"]:
        row(tipo="resumen", consulta=s["intencion"], intencion=s["intencion"], clics=s["clics"],
            impresiones=s["impresiones"], posicion=s["posicion"] or "", periodo=period,
            hallazgo=f"{s['consultas']} consultas · {s['paginas']} páginas del sitio")
    for q in data["consultas"]:
        row(tipo="consulta", periodo=period, **{k: v for k, v in q.items() if not k.startswith("_")})
    for p in data["paginas"]:
        row(tipo="pagina", periodo=period, **p)
    bing_period = f"{result.bing.get('start', '')} a {result.bing.get('end', '')}" if result.bing else ""
    for q in analyze_bing(result)[:MAX_QUERY_ROWS]:
        row(tipo="consulta_bing", periodo=bing_period, **q)
    return rows
