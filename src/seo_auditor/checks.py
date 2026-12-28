"""Reglas de la fase 1. Cada regla usa un id de rules/rules.yaml."""

from __future__ import annotations

import json
import re
from collections import defaultdict

from . import attacks, geo, keywords, risk
from .models import CrawlResult, Issue, PageRecord
from .rules import Rule
from .urls import Scope, canon_key, normalize_url

MAX_REDIRECT_HOPS = 10
IFRAME_MAX_WORDS = 80
_MEDIA_EMBED_RE = re.compile(
    r"youtube(?:-nocookie)?\.com|youtu\.be|vimeo\.com|google\.[a-z.]+/maps|maps\.google|recaptcha|spotify\.com|"
    r"soundcloud\.com|calendly\.com|gstatic\.com/(?!atari/embeds[^#]*#sites-embed)|facebook\.com/plugins|instagram\.com/p/|tiktok\.com|player\.", re.I)

RECOMMENDATIONS = {
    "TECH-001": "Corregir o quitar el enlace, o redirigir la URL rota (301) a su equivalente más cercano.",
    "TECH-002": "Actualizar o quitar el enlace saliente roto.",
    "TECH-003": "Apuntar el enlace y la redirección directamente a la URL final (una sola redirección).",
    "TECH-004": "Romper el bucle: definir un destino final que responda 200.",
    "TECH-005": "Si la página debe indexarse, quitar noindex; si no, sacarla del sitemap.",
    "TECH-006": "Dejar en el sitemap solo URLs que respondan 200 e indexables.",
    "TECH-008": "Hacer que el canonical apunte a una URL que responda 200 (idealmente la propia página).",
    "TECH-009": "Verificar que el canonical sea intencional; si es error de plantilla, apuntar a la propia URL.",
    "TECH-010": "O se permite en robots.txt, o se deja de enlazar internamente.",
    "TECH-011": "Servir el recurso o enlace por HTTPS.",
    "TECH-007": "Enlazar la página desde la navegación o desde contenido relacionado, o sacarla del sitemap si no debe indexarse.",
    "SCH-001": "Corregir la sintaxis del JSON-LD (coma final, comillas, llaves) y validar el resultado.",
    "INT-001": "Agregar en la página alternativa el hreflang de retorno hacia esta URL.",
    "ONP-001": "Agregar un title único y descriptivo.",
    "ONP-002": "Dar a cada URL un title propio.",
    "ONP-003": "Agregar una meta description única que resuma la página.",
    "ONP-004": "Agregar un H1 que describa el tema de la página.",
    "ONP-005": "Dejar un único H1 y usar H2/H3 para el resto.",
    "ONP-007": "El texto de esta página casi no existe: su contenido está dentro de un iframe, y Google lo asocia a la dirección del iframe, no a esta página. Pasá ese contenido a texto y encabezados de la propia página (en Google Sites, usá bloques de texto y títulos del editor en vez de «Insertar → Incorporar código», de una página o de un documento incrustado).",
    "ONP-008": "Reescribir el title: entre 15 y 65 caracteres, con la búsqueda principal al comienzo y el beneficio después.",
    "ONP-009": "Reescribir la meta description: entre 50 y 175 caracteres, que responda lo que busca la persona y la invite a entrar.",
    "ONP-010": "Dar a cada página una meta description propia; si no se puede escribir una, mejor dejarla vacía y que Google arme el extracto.",
    "ONP-011": "Ordenar los encabezados sin saltar niveles (H1, luego H2, luego H3).",
    "ONP-012": "Declarar width y height en cada imagen (o usar aspect-ratio en CSS) para reservar el espacio antes de que cargue.",
    "SCH-002": "Completar los campos que faltan del schema (Producto: name y offers, review o aggregateRating; Negocio local: name y address) y validarlo con la prueba de resultados enriquecidos de Google.",
    "PERF-006": "Todavía no es malo, pero falta para estar en verde: optimizar la imagen principal (LCP), reservar espacio a imágenes y anuncios (CLS) y reducir JavaScript que bloquea (INP).",
    "GSC-004": "Mirar el motivo en Search Console (inspección de URL): si es contenido delgado o repetido, ampliarlo o fusionarlo; si es poco enlazado, sumar enlaces internos; si no debe indexarse, sacarlo del sitemap.",
    "GSC-005": "Google considera principal a otra URL: unificar el canonical, las redirecciones y los enlaces internos hacia la versión que querés posicionar, o consolidar el contenido duplicado.",
    "ONP-013": "Ampliar la página con contenido útil propio (qué es, para quién, precios o condiciones, preguntas frecuentes) o, si no tiene razón de existir, fusionarla con otra o sacarla del índice.",
    "ONP-014": "Diferenciar el texto de cada página (cada una responde una búsqueda distinta) o dejar una sola y redirigir la otra con 301.",
    "ONP-015": "Agregar las etiquetas og:title y og:image (y og:description) en la plantilla; la mayoría de los plugins de SEO lo hacen con un clic.",
    "ONP-016": "Reemplazar «leer más» o «aquí» por el nombre de la página de destino, por ejemplo «ver planes de portabilidad».",
    "TECH-013": "Enlazar la página desde la portada, el menú o páginas relacionadas para dejarla a 3 clics o menos.",
    "TECH-014": "Activar compresión gzip o brotli en el servidor, CDN o plugin de caché.",
    "TECH-015": "Reducir el HTML: sacar CSS y JavaScript en línea, paginar listados enormes, quitar datos repetidos.",
    "TECH-016": "Agregar la cabecera Strict-Transport-Security en el servidor o CDN, una vez confirmado que todo el sitio funciona por HTTPS.",
    "TECH-017": "Renovar el certificado ya (en la mayoría de los hostings es un botón) y activar la renovación automática.",
    "TECH-021": "Elegir una sola versión (con o sin www) y redirigir la otra con 301 a esa, incluyendo https.",
    "TECH-022": "Redirigir con 301 una de las dos formas (con o sin barra final) a la otra, o declarar el canonical de la elegida.",
    "GEO-007": "Empezar la página con una respuesta de 2 o 3 oraciones a la pregunta principal y recién después desarrollar.",
    "GEO-008": "Unificar el nombre y el teléfono de la empresa en el schema, la portada, el pie y los perfiles externos (Google Business, redes).",
    "TECH-019": "Dejar en robots.txt solo User-agent, Allow, Disallow, Sitemap y Crawl-delay; para sacar una página de Google usar la etiqueta noindex en la página.",
    "TECH-020": "Hacer que el sitemap incluya <lastmod> con la fecha real de la última modificación de cada página (la mayoría de los CMS tienen un ajuste para eso).",
    "INT-002": "Agregar en cada página una línea hreflang que apunte a sí misma, además de las de las otras versiones.",
    "INT-003": "Usar códigos ISO: idioma en minúsculas (es), opcionalmente con país en mayúsculas separado por guion (es-AR), o x-default.",
    "TECH-018": "Agregar una línea «Sitemap: https://tu-dominio/sitemap.xml» al final de robots.txt.",
    "ONP-006": "Agregar un atributo alt descriptivo (o alt vacío si la imagen es decorativa).",
}


RECOMMENDATIONS.update(attacks.RECOMMENDATIONS)
RECOMMENDATIONS.update(geo.RECOMMENDATIONS)
RECOMMENDATIONS.update(keywords.RECOMMENDATIONS)


class _Emitter:
    def __init__(self, rules: dict[str, Rule], mode: str):
        self.rules = rules
        self.mode = mode
        self.issues: list[Issue] = []
        self._seen: set[tuple[str, str, str]] = set()

    def add(self, rule_id: str, url: str, detail: str = "", target: str = "") -> None:
        rule = self.rules[rule_id]
        if self.mode not in rule.modes:
            return
        key = (rule_id, url, target)
        if key in self._seen:
            return
        self._seen.add(key)
        self.issues.append(Issue(rule_id=rule_id, url=url, severity=rule.severity,
                                 category=rule.category, detail=detail, target=target, hat=rule.hat))


def follow_redirects(pages: dict[str, PageRecord], start: str) -> tuple[list[str], str, bool]:
    """Recorre la cadena de redirecciones desde `start`. Devuelve (saltos, url_final, hay_bucle)."""
    hops: list[str] = []
    seen = {start}
    current = start
    while True:
        rec = pages.get(current)
        if rec is None or not rec.redirect_to:
            return hops, current, False
        nxt = normalize_url(rec.redirect_to)
        hops.append(nxt)
        if nxt in seen:
            return hops, nxt, True
        if len(hops) >= MAX_REDIRECT_HOPS:
            return hops, nxt, False
        seen.add(nxt)
        current = nxt


def _is_alias(p: PageRecord, pages: dict[str, PageRecord]) -> bool:
    """Variante de otra URL ya rastreada (p. ej. /index.html frente a /) que declara a esa otra como canonical.

    Es la misma página, no otra: no se cuentan dos veces sus issues. Sin canonical no hay alias.
    """
    if not p.is_content_page or not p.canonical:
        return False
    canon = normalize_url(p.canonical)
    return canon != p.url and canon in pages and canon_key(canon) == canon_key(p.url)


def _is_error(rec: PageRecord) -> bool:
    return rec.status == 0 or rec.status >= 400


TITLE_MAX, TITLE_MIN, DESC_MAX, DESC_MIN, IMG_NODIM_MIN = 65, 15, 175, 50, 3
THIN_WORDS = 150
DUP_JACCARD, DUP_MIN_WORDS, DUP_MAX_PAGES = 0.9, 100, 400
DEEP_CLICKS = 4
NOCOMPRESS_BYTES, HEAVY_HTML_BYTES = 30000, 1_000_000
CERT_WARN_DAYS = 21
GENERIC_ANCHORS = {"aqui", "aca", "click aqui", "clic aqui", "haz click aqui", "haga clic aqui", "leer mas", "ver mas", "mas info",
                   "mas informacion", "saber mas", "conoce mas", "read more", "click here", "here", "learn more", "more", "link"}
LCP_OK, CLS_OK, INP_OK = 2500, 0.1, 200      # umbral entre «bueno» y «mejorable» (web.dev)


def geo_schema_gaps(blocks: list[str]) -> list[str]:
    """Campos que faltan en schema de Producto o de Negocio local (solo bloques con JSON válido)."""
    out: list[str] = []
    for node in geo._jsonld_nodes(blocks):
        types = node.get("@type")
        types = types if isinstance(types, list) else [types]
        types = {str(t) for t in types if t}
        if "Product" in types:
            miss = [k for k in ("name",) if not node.get(k)]
            if not any(node.get(k) for k in ("offers", "review", "aggregateRating")):
                miss.append("offers, review o aggregateRating")
            if miss:
                out.append("Product sin " + " ni ".join(miss))
        if types & {"LocalBusiness", "Store", "Restaurant", "ProfessionalService"}:
            miss = [k for k in ("name", "address") if not node.get(k)]
            if miss:
                out.append("Negocio local sin " + " ni ".join(miss))
    return list(dict.fromkeys(out))


LCP_POOR, CLS_POOR, INP_POOR, TBT_POOR, TTFB_SLOW, SCORE_LOW = 4000, 0.25, 500, 600, 1800, 50


def _perf_checks(em: "_Emitter", result: CrawlResult) -> None:
    for row in result.perf:
        if row.get("error"):
            continue
        url = row["url"]
        field = row.get("field") or {}
        lab = {k: row.get(k) for k in ("lcp_ms", "cls", "tbt_ms", "ttfb_ms", "score")}

        def fmt(ms):
            return f"{ms / 1000:.1f} s"
        lcp = [f"laboratorio {fmt(lab['lcp_ms'])}"] if (lab["lcp_ms"] or 0) > LCP_POOR else []
        if (field.get("lcp_ms") or 0) > LCP_POOR:
            lcp.append(f"campo p75 {fmt(field['lcp_ms'])}")
        if lcp:
            em.add("PERF-001", url, "LCP malo: " + ", ".join(lcp) + (" (campo = origen completo)" if len(lcp) > 1 or "campo" in lcp[0] else ""))
        cls = [f"laboratorio {lab['cls']:.2f}"] if (lab["cls"] or 0) > CLS_POOR else []
        if (field.get("cls") or 0) > CLS_POOR:
            cls.append(f"campo p75 {field['cls']:.2f}")
        if cls:
            em.add("PERF-002", url, "CLS malo: " + ", ".join(cls))
        inter = [f"TBT laboratorio {lab['tbt_ms']:.0f} ms"] if (lab["tbt_ms"] or 0) > TBT_POOR else []
        if (field.get("inp_ms") or 0) > INP_POOR:
            inter.append(f"INP campo p75 {field['inp_ms']:.0f} ms")
        if inter:
            em.add("PERF-003", url, "interactividad mala: " + ", ".join(inter))
        if lab["score"] is not None and lab["score"] < SCORE_LOW:
            em.add("PERF-004", url, f"puntaje Lighthouse móvil {lab['score']}/100")
        ttfb = [f"laboratorio {lab['ttfb_ms']:.0f} ms"] if (lab["ttfb_ms"] or 0) > TTFB_SLOW else []
        if (field.get("ttfb_ms") or 0) > TTFB_SLOW:
            ttfb.append(f"campo p75 {field['ttfb_ms']:.0f} ms")
        if ttfb:
            em.add("PERF-005", url, "TTFB alto: " + ", ".join(ttfb))
        mid = []
        lcp_v = field.get("lcp_ms") or lab["lcp_ms"] or 0
        cls_v = field.get("cls") if field.get("cls") is not None else (lab["cls"] or 0)
        inp_v = field.get("inp_ms") or 0
        if LCP_OK < lcp_v <= LCP_POOR:
            mid.append(f"LCP {lcp_v / 1000:.1f} s")
        if CLS_OK < cls_v <= CLS_POOR:
            mid.append(f"CLS {cls_v:.2f}")
        if INP_OK < inp_v <= INP_POOR:
            mid.append(f"INP {inp_v:.0f} ms")
        if mid:
            em.add("PERF-006", url, "rango mejorable: " + ", ".join(mid))


def _gsc_checks(em: "_Emitter", result: CrawlResult, pages: dict, scope) -> None:
    from .gsc import expected_ctr
    from .urls import canon_key

    gsc_pages = {canon_key(r["key"]): r for r in result.gsc.get("pages", []) if scope is None or scope.contains(r["key"])}
    total_impr = sum(r["impressions"] for r in gsc_pages.values())
    crawled = {canon_key(u): p for u, p in pages.items()}
    window = f"{result.gsc.get('start', '')} a {result.gsc.get('end', '')}"
    if total_impr >= 500:                 # sin tráfico en la propiedad, "cero impresiones" no dice nada
        for url, p in pages.items():
            if p.indexable and not _is_alias(p, pages) and canon_key(url) not in gsc_pages:
                em.add("GSC-001", url, f"0 impresiones entre {window}")
    for key, r in gsc_pages.items():
        exp = expected_ctr(r["position"])
        if r["impressions"] >= 100 and exp and r["ctr"] < exp / 2:
            target = crawled.get(key)
            em.add("GSC-002", target.url if target else r["key"],
                   f"{r['impressions']} impresiones, posición media {r['position']:.1f}, CTR {r['ctr'] * 100:.1f}% (esperable ≥ {exp * 50:.1f}%)")
    for ins in result.gsc.get("inspection", []):
        page = crawled.get(canon_key(ins.get("url", "")))
        if page is None:
            continue
        if page.in_sitemap and page.indexable and not _is_alias(page, pages) and ins.get("verdict") not in ("PASS", None, ""):
            em.add("GSC-004", page.url, f"Google la inspeccionó y no está indexada: {ins.get('coverage') or ins.get('verdict')}")
        gc, uc = ins.get("google_canonical", ""), ins.get("user_canonical", "")
        if gc and uc and canon_key(gc) != canon_key(uc):
            em.add("GSC-005", page.url, f"Google eligió {gc[:90]} y la página declara {uc[:90]}")
    if not result.truncated:
        for key, r in gsc_pages.items():
            if key not in crawled and r["impressions"] >= 5:
                em.add("GSC-003", r["key"], f"{r['impressions']} impresiones entre {window}; el crawl no la encontró")


_HREFLANG_OK = re.compile(r"^(x-default|[a-z]{2,3}(-[A-Za-z]{4})?(-([A-Z]{2}|[0-9]{3}))?)$")
_ROBOTS_KNOWN = {"user-agent", "allow", "disallow", "sitemap", "crawl-delay", "host", "clean-param"}


def _robots_unknown(text: str) -> list[str]:
    out = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        key = line.split(":", 1)[0].strip().lower() if ":" in line else ""
        if key not in _ROBOTS_KNOWN:
            out.append(line)
    return out


def run_checks(result: CrawlResult, rules: dict[str, Rule], scope: Scope | None = None) -> list[Issue]:
    scope = scope or Scope(result.domain)
    em = _Emitter(rules, result.mode)
    pages = result.pages

    redirect_targets = {normalize_url(p.redirect_to) for p in pages.values() if p.redirect_to}
    covered: set[str] = set()  # URLs ya recorridas desde el inicio de alguna cadena

    # Enlaces entrantes por URL canónica-equivalente (/ e /index.html cuentan como la misma)
    inlinks: dict[str, set[str]] = defaultdict(set)
    for q in pages.values():
        if q.status == 200:
            for link in q.links:
                if canon_key(link) != canon_key(q.url):
                    inlinks[canon_key(link)].add(q.url)
        if q.redirect_to and canon_key(q.redirect_to) != canon_key(q.url):
            inlinks[canon_key(q.redirect_to)].add(q.url)

    for p in pages.values():
        alias = _is_alias(p, pages)

        # ---------- Técnico ----------
        if p.status == 200 and not alias:
            for link in dict.fromkeys(p.links):
                if scope.contains(link):
                    t = pages.get(link)
                    if t is not None and _is_error(t):
                        em.add("TECH-001", p.url, f"enlace a {link} responde {t.status or 'sin respuesta'}", link)
                elif not scope.same_host(link):
                    status = result.external.get(link)
                    if status is not None and (status == 0 or status >= 400):
                        em.add("TECH-002", p.url, f"enlace externo {link} responde {status or 'sin respuesta'}", link)

        if p.redirect_to and p.url not in redirect_targets:
            hops, final, loop = follow_redirects(pages, p.url)
            covered.update([p.url] + hops)
            if loop:
                em.add("TECH-004", p.url, "bucle de redirecciones: " + " → ".join([p.url] + hops), final)
            elif len(hops) >= 2:
                em.add("TECH-003", p.url, f"{len(hops)} redirecciones: " + " → ".join([p.url] + hops), final)

        if p.in_sitemap and p.status == 200 and p.noindex:
            em.add("TECH-005", p.url, "está en el sitemap pero tiene noindex")

        if p.is_content_page and p.canonical:
            canon = normalize_url(p.canonical)
            t = pages.get(canon)
            if t is not None:
                if _is_error(t) or t.redirect_to:
                    why = f"responde {t.status}" if _is_error(t) else f"redirige a {t.redirect_to}"
                    em.add("TECH-008", p.url, f"canonical {canon} {why}", canon)
                elif t.indexable and canon_key(canon) != canon_key(p.url):
                    em.add("TECH-009", p.url, f"canonical apunta a otra URL indexable: {canon}", canon)

        if p.url.startswith("https://") and p.is_content_page:
            for res in dict.fromkeys(p.resources):
                if res.startswith("http://"):
                    em.add("TECH-011", p.url, f"recurso por HTTP en página HTTPS: {res}", res)
            for link in dict.fromkeys(p.links):
                if link.startswith("http://") and scope.same_host(link):
                    em.add("TECH-011", p.url, f"enlace interno por HTTP: {link}", link)

        # ---------- On-page ----------
        if p.is_content_page and not alias:
            if p.title is None or not p.title.strip():
                em.add("ONP-001", p.url, "sin title" if p.title is None else "title vacío")
            if p.h1_count > 1:
                em.add("ONP-005", p.url, f"{p.h1_count} H1")
            embeds = [u for u in p.visible_iframes if not _MEDIA_EMBED_RE.search(u)]
            if embeds and p.main_word_count < IFRAME_MAX_WORDS:
                em.add("ONP-007", p.url, f"{p.main_word_count} palabras propias y un iframe hacia {embeds[0][:80]}")
            for img in p.images:
                if not img["has_alt"]:
                    em.add("ONP-006", p.url, f"imagen sin alt: {img['src']}", img["src"])
            for n, block in enumerate(p.jsonld, 1):
                try:
                    if not block.strip():
                        raise ValueError("bloque vacío")
                    json.loads(block)
                except ValueError as exc:  # JSONDecodeError es subclase de ValueError
                    em.add("SCH-001", p.url, f"JSON-LD #{n} inválido: {str(exc)[:120]}", f"jsonld-{n}")
        if p.indexable and not alias:
            title = (p.title or "").strip()
            if title and (len(title) > TITLE_MAX or len(title) < TITLE_MIN):
                em.add("ONP-008", p.url, f"title de {len(title)} caracteres")
            desc = (p.meta_description or "").strip()
            if desc and (len(desc) > DESC_MAX or len(desc) < DESC_MIN):
                em.add("ONP-009", p.url, f"meta description de {len(desc)} caracteres")
            lv = p.heading_levels
            skips = [(a, b) for a, b in zip(lv, lv[1:]) if b > a + 1]
            if skips:
                em.add("ONP-011", p.url, f"salta de H{skips[0][0]} a H{skips[0][1]}" + (f" (y {len(skips) - 1} más)" if len(skips) > 1 else ""))
            nodim = [i["src"] for i in p.images if not i.get("has_dims", True)]
            if len(nodim) >= IMG_NODIM_MIN:
                em.add("ONP-012", p.url, f"{len(nodim)} imágenes sin width y height, por ejemplo {nodim[0][:80]}")
            for fields_msg in geo_schema_gaps(p.jsonld):
                em.add("SCH-002", p.url, fields_msg, fields_msg)
            # Si ONP-007 ya marcó esta página, el texto flaco es el mismo problema: no se cobra dos veces.
            in_iframe = any(i.rule_id == "ONP-007" and i.url == p.url for i in em.issues)
            if p.main_word_count < THIN_WORDS and not p.rendered_only and not in_iframe:
                em.add("ONP-013", p.url, f"{p.main_word_count} palabras de texto propio")
            if not p.has_og and result.mode in ("own", "client"):
                em.add("ONP-015", p.url, "falta og:title u og:image")
            generic = [t for _, t, hidden in p.anchors if not hidden and keywords.fold(t).strip() in GENERIC_ANCHORS]
            if len(generic) >= 3:
                em.add("ONP-016", p.url, f"{len(generic)} enlaces con texto genérico, por ejemplo «{generic[0]}»")
            if p.depth >= DEEP_CLICKS:
                em.add("TECH-013", p.url, f"a {p.depth} clics de la portada")
            if p.html_bytes > NOCOMPRESS_BYTES and not p.content_encoding and result.mode in ("own", "client"):
                em.add("TECH-014", p.url, f"{p.html_bytes // 1024} KB sin compresión")
            if p.html_bytes > HEAVY_HTML_BYTES:
                em.add("TECH-015", p.url, f"HTML de {p.html_bytes / 1_000_000:.1f} MB")
            if not (p.meta_description or "").strip():
                em.add("ONP-003", p.url, "sin meta description")
            if p.h1_count == 0:
                em.add("ONP-004", p.url, "sin H1")

    # Contenido casi duplicado: similitud de Jaccard entre los textos principales (tope de páginas para no explotar el tiempo).
    cands = [p for p in pages.values() if p.indexable and not _is_alias(p, pages) and len(p.main_words) >= DUP_MIN_WORDS][:DUP_MAX_PAGES]
    for ix, a in enumerate(cands):
        for b in cands[ix + 1:]:
            la, lb = len(a.main_words), len(b.main_words)
            if min(la, lb) / max(la, lb) < DUP_JACCARD:
                continue
            inter = len(a.main_words & b.main_words)
            if inter / (la + lb - inter) >= DUP_JACCARD:
                em.add("ONP-014", b.url, f"texto casi igual (≥{int(DUP_JACCARD * 100)}%) al de {a.url}", a.url)

    root = pages.get(Scope(result.domain).root) or next(iter(pages.values()), None)
    if result.mode in ("own", "client"):
        if result.cert_days is not None and result.cert_days < CERT_WARN_DAYS:
            em.add("TECH-017", Scope(result.domain).root, "el certificado ya venció o no valida" if result.cert_days < 0
                   else f"el certificado vence en {result.cert_days} días")
        if root is not None and root.url.startswith("https://") and root.is_content_page and not root.hsts:
            em.add("TECH-016", root.url, "la portada no envía Strict-Transport-Security")
        if result.robots_status == 200 and "sitemap:" not in result.robots_text.lower():
            em.add("TECH-018", result.robots_url, "robots.txt sin línea Sitemap")

    if result.mode in ("own", "client"):
        if result.robots_status == 200:
            bad = _robots_unknown(result.robots_text)
            if bad:
                em.add("TECH-019", result.robots_url, f"{len(bad)} línea(s) que Google ignora, por ejemplo «{bad[0][:60]}»")
        if len(result.sitemap_urls) >= 5 and result.sitemap_lastmod == 0:
            em.add("TECH-020", result.sitemap_urls[0], f"{len(result.sitemap_urls)} URLs en el sitemap y ninguna con lastmod")
    for p in pages.values():
        if p.is_content_page and p.hreflang and not _is_alias(p, pages):
            if not any(canon_key(normalize_url(h)) == canon_key(p.url) for _, h in p.hreflang):
                em.add("INT-002", p.url, "declara hreflang pero no se incluye a sí misma")
            wrong = [l for l, _ in p.hreflang if not _HREFLANG_OK.match(l)]
            if wrong:
                em.add("INT-003", p.url, f"código hreflang inválido: «{wrong[0]}»")

    if result.mode in ("own", "client"):
        hv = result.host_variant
        if hv and hv.get("status") == 200:
            em.add("TECH-021", hv["url"], "el host alternativo responde 200 sin redirigir a la versión elegida")
        sv = result.slash_variant
        if sv and sv.get("status") == 200:
            canon = canon_key(sv["canonical"]) if sv.get("canonical") else ""
            if canon not in (canon_key(sv["url"]), canon_key(sv["page"])) or not canon:
                em.add("TECH-022", sv["url"], f"también responde 200 sin redirigir ni declarar canonical (duplica {sv['page']})")

    by_desc: dict[str, list[str]] = defaultdict(list)
    for p in pages.values():
        d = " ".join((p.meta_description or "").split()).casefold()
        if p.indexable and d and not _is_alias(p, pages):
            by_desc[d].append(p.url)
    for d, urls in by_desc.items():
        if len(urls) > 1:
            for u in urls:
                em.add("ONP-010", u, f"misma meta description en {len(urls)} URLs: «{d[:70]}»", d[:60])

    # Bucles puros (A→B→A): todos sus miembros son destino de otro, así que ninguno es "inicio de cadena".
    reported_cycles: set[frozenset] = set()
    for p in pages.values():
        if p.redirect_to and p.url not in covered:
            hops, final, loop = follow_redirects(pages, p.url)
            covered.update([p.url] + hops)
            if loop:
                members = frozenset([p.url] + hops)
                if members not in reported_cycles:
                    reported_cycles.add(members)
                    head = min(members)
                    em.add("TECH-004", head, "bucle de redirecciones: " + " → ".join([p.url] + hops), final)

    # Huérfanas: en el sitemap pero sin ningún enlace interno. Con crawl truncado faltan datos de
    # enlaces entrantes, así que la regla se omite para no generar falsos positivos.
    if not result.truncated:
        root_key = canon_key(scope.root)
        for url in result.sitemap_urls:
            p = pages.get(url)
            if p is None or not p.is_content_page or _is_alias(p, pages) or canon_key(url) == root_key:
                continue
            if not inlinks.get(canon_key(url)):
                em.add("TECH-007", url, "está en el sitemap pero ninguna página rastreada la enlaza")

    # Hreflang sin enlace de retorno
    for p in pages.values():
        if not p.is_content_page or _is_alias(p, pages):
            continue
        for lang, target in p.hreflang:
            t_url = normalize_url(target)
            if canon_key(t_url) == canon_key(p.url):
                continue  # auto-referencia
            tp = pages.get(t_url)
            if tp is None or not tp.is_content_page:
                continue
            back = {canon_key(h) for _, h in tp.hreflang}
            if canon_key(p.url) not in back:
                em.add("INT-001", p.url, f"hreflang {lang} → {t_url}, que no declara el retorno", t_url)

    # Sitemap con URLs que no sirven
    for url in result.sitemap_urls:
        p = pages.get(url)
        if p is None:
            continue
        if _is_error(p):
            em.add("TECH-006", url, f"URL del sitemap responde {p.status or 'sin respuesta'}")
        elif p.redirect_to:
            em.add("TECH-006", url, f"URL del sitemap redirige a {p.redirect_to}", p.redirect_to)

    # Bloqueadas por robots.txt pero enlazadas
    for blocked, sources in result.blocked_links.items():
        if sources:
            em.add("TECH-010", blocked, f"bloqueada por robots.txt y enlazada desde {len(sources)} página(s)")

    # Títulos duplicados entre páginas indexables
    by_title: dict[str, list[str]] = defaultdict(list)
    for p in pages.values():
        if p.indexable and p.title and p.title.strip() and not _is_alias(p, pages):
            by_title[p.title.strip().casefold()].append(p.url)
    for urls in by_title.values():
        if len(urls) > 1:
            for u in urls:
                em.add("ONP-002", u, f"title repetido en {len(urls)} URLs")

    # ---------- Rendimiento (fase 4) ----------
    _perf_checks(em, result)
    if result.gsc_status == "ok":
        _gsc_checks(em, result, pages, scope)
        keywords.keyword_signals(em, result, pages)

    # ---------- Señales de riesgo (fase 5): solo detección ----------
    own_host = risk._host(result.domain)
    for p in pages.values():
        if not p.is_content_page or _is_alias(p, pages):
            continue
        hit, detail = risk.hidden_text_signal(p)
        if hit:
            em.add("RSK-001", p.url, detail)
        hit, detail, target = risk.hidden_links_signal(p, own_host)
        if hit:
            em.add("RSK-002", p.url, detail, target)
        for host, why in risk.spam_links(p, own_host):
            em.add("RSK-004", p.url, why, host)
        sim = p.cloak.get("similarity")
        if sim is not None and sim < risk.CLOAK_MAX_SIMILARITY:
            em.add("RSK-003", p.url, f"similitud {sim:.2f} entre usuario y Googlebot"
                   + (f"; title distinto: {p.cloak.get('title_bot', '')!r}" if p.cloak.get("title_user") != p.cloak.get("title_bot") else ""))
    for directory, cluster in risk.doorway_clusters([p for p in pages.values() if not _is_alias(p, pages)]):
        first = sorted(cluster, key=lambda x: x.url)[0]
        em.add("RSK-005", first.url, f"{len(cluster)} páginas casi idénticas en {directory}", directory)

    # ---------- Compromiso del sitio, zona gris y buenas prácticas (solo detección) ----------
    live = {u: p for u, p in pages.items()}
    attacks.page_signals(em, result, live, own_host, _is_alias)
    attacks.site_signals(em, result, live, own_host, _is_alias)
    result.ai_bots = geo.ai_bot_matrix(result)
    geo.geo_signals(em, result, live, _is_alias)

    order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    em.issues.sort(key=lambda i: (order.get(i.severity, 9), i.rule_id, i.url, i.target))
    return em.issues
