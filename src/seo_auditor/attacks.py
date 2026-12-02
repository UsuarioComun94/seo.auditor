"""Compromiso del sitio (hackeo, SEO negativo), zona gris y buenas prácticas de confianza. SOLO DETECCIÓN.

Nada de esto ejecuta técnicas grey/black hat: mira el sitio y dice qué patrones tiene, con evidencia y qué hacer.
Son señales, no veredictos: cada regla tiene umbrales conservadores y una contraparte legítima probada.

Lo que NO se puede ver desde un rastreo público y requiere Search Console o herramientas de enlaces:
enlaces entrantes tóxicos, contenido copiado en otros sitios, acciones manuales y avisos de seguridad de Google.
Ver docs/RISK.md.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from urllib.parse import urlsplit

from .models import CrawlResult, Issue, PageRecord
from .risk import _host, _is_safe

ATK_SPAM_RE = re.compile(
    r"viagra|cialis|levitra|sildenafil|tadalafil|\bporn|\bxxx\b|\bcasino|\bpoker\b|payday ?loan|\bescort|"
    r"replica ?(?:watch|rolex|bag|handbag)|louis ?vuitton|gucci ?outlet|ugg ?boots|cheap ?(?:nfl|nike|jersey|oakley)|"
    r"online ?pharmacy|bet365|sex ?cam|hentai", re.IGNORECASE)
CJK_MIN_RATIO = 0.3
CJK_MIN_WORDS = 10
NOINDEX_MIN_PAGES = 5
NOINDEX_MIN_SHARE = 0.3
STUFF_REPEAT = 3                  # misma palabra (>=4 letras) 3 veces o más en un title/meta
STUFF_SEPARATORS = 6
THIN_MAX_WORDS = 100
THIN_MIN_PAGES = 5
THIN_MIN_SHARE = 0.4
NEW_URLS_MIN = 20
NEW_URLS_SHARE = 0.3
CHANGED_MIN_COMMON = 5
CHANGED_SHARE = 0.3
LOST_MIN = 5
LOST_SHARE = 0.2
TRUST_PATTERNS = {
    "contacto": re.compile(r"contact|contacto|escribinos|comunicate", re.I),
    "quiénes somos": re.compile(r"about|nosotros|quienes|quiénes|equipo|empresa", re.I),
    "privacidad o términos": re.compile(r"privac|terminos|términos|terms|legal|cookies", re.I),
}
SELF_REVIEW_TYPES = re.compile(
    r"^(Organization|LocalBusiness|Corporation|Store|Restaurant|ProfessionalService|Dentist|Physician|"
    r"LegalService|RealEstateAgent|AutoRepair|HealthAndBeautyBusiness|HomeAndConstructionBusiness|Service)$")

POLICY = {
    "spam": "https://developers.google.com/search/docs/essentials/spam-policies",
    "hacked": "https://web.dev/articles/faq-for-hacked-sites",
    "indexing": "https://developers.google.com/search/docs/crawling-indexing/block-indexing",
    "robots": "https://developers.google.com/search/docs/crawling-indexing/robots/intro",
    "canonical": "https://developers.google.com/search/docs/crawling-indexing/consolidate-duplicate-urls",
    "reviews": "https://developers.google.com/search/docs/appearance/structured-data/review-snippet",
    "links": "https://developers.google.com/search/docs/crawling-indexing/qualify-outbound-links",
    "mobile": "https://developers.google.com/search/docs/crawling-indexing/mobile/mobile-sites-mobile-first-indexing",
    "http": "https://developers.google.com/crawling/docs/troubleshooting/http-status-codes",
}

POLICY_BY_RULE = {
    "ATK-001": "hacked", "ATK-002": "hacked", "ATK-003": "spam", "ATK-004": "spam", "ATK-005": "hacked",
    "ATK-006": "hacked", "ATK-007": "robots", "ATK-008": "indexing", "ATK-009": "indexing", "ATK-010": "canonical",
    "ATK-011": "hacked", "ATK-012": "hacked", "ATK-013": "hacked", "GRY-001": "spam", "GRY-002": "links",
    "GRY-003": "reviews", "GRY-004": "spam", "TECH-012": "http", "WHT-004": "mobile",
}

RECOMMENDATIONS = {
    "ATK-001": "Posible contenido inyectado. Revisá la página y la base de datos, limpiá o restaurá desde un backup, cambiá todas las contraseñas, actualizá plugins y tema, y pedí una revisión en Search Console (Problemas de seguridad).",
    "ATK-002": "Texto en japonés/chino/coreano en un sitio que no lo usa: es el patrón del hackeo de palabras clave en japonés. Buscá archivos y páginas nuevas en el servidor, limpiá y cambiá las credenciales.",
    "ATK-003": "Si la redirección no es intencional, es probable que el sitio esté comprometido: buscá reglas en .htaccess, plugins y el código del tema. Si es intencional (p. ej. a una tienda propia), podés ignorar este aviso.",
    "ATK-004": "Visitas desde Google se mandan a otro sitio y el dueño no lo nota. Revisá .htaccess, scripts del tema y plugins; es un hackeo clásico. Probá la página desde un buscador, en una ventana privada.",
    "ATK-005": "Código ofuscado en la página. Los minificados normales no usan estos patrones: comparalo con tu tema original o restaurá desde un backup limpio.",
    "ATK-006": "Iframe oculto hacia otro dominio: típico de inyección de anuncios o malware. Quitalo y averiguá cómo entró (plugin o credenciales).",
    "ATK-007": "robots.txt prohíbe todo el sitio a todos los bots. Si no fue intencional (sitio de pruebas, error o sabotaje), restaurá el robots.txt correcto y pedí re-rastreo.",
    "ATK-008": "La portada tiene noindex: Google dejará de mostrar el sitio. Si no es intencional, quitá el noindex (meta o X-Robots-Tag) y pedí re-indexación.",
    "ATK-009": "Gran parte del sitio tiene noindex. Revisá si es un ajuste del CMS, un plugin o un cambio no autorizado.",
    "ATK-010": "El canonical apunta a otro dominio: le cede tu posicionamiento a ese sitio. Si no es intencional, corregí la plantilla o buscá una inyección.",
    "ATK-011": "Aparecieron muchas URLs nuevas desde la corrida anterior. Si no las publicaste vos, revisá el sitemap, el servidor y los usuarios del CMS: es lo habitual tras un hackeo de páginas spam.",
    "ATK-012": "Cambiaron los títulos de muchas páginas respecto de la corrida anterior. Si no fue una decisión tuya, revisá accesos y plugins de SEO.",
    "ATK-013": "Muchas páginas que antes respondían ahora fallan. Revisá hosting, redirecciones y si se borró contenido.",
    "GRY-001": "Reescribí el title/meta para personas: una idea por título, sin repetir la palabra clave. La repetición no suma y puede leerse como spam.",
    "GRY-002": "Google pide marcar con rel=\"sponsored\" los enlaces pagos; los de afiliado suelen caer en ese caso. Alternativa segura: mantener el enlace, calificarlo y aclarar la relación al lector.",
    "GRY-003": "Las reseñas propias en el schema de tu negocio no generan estrellas y pueden ser acción manual. Alternativa segura: mostrar reseñas de terceros reales (Google Business) sin marcarlas como tuyas en el schema.",
    "GRY-004": "Muchas páginas con muy poco texto. Alternativa segura: consolidarlas en menos páginas con contenido útil o ampliarlas con información propia.",
    "TECH-012": "Configurá el servidor/CMS para devolver 404 real a URLs inexistentes (y una página de error útil).",
    "WHT-001": "Agregá y enlazá desde la portada las páginas de contacto, quiénes somos y privacidad: refuerzan la confianza del sitio (E-E-A-T).",
    "WHT-002": "Agregá datos estructurados Organization o LocalBusiness (y WebSite) en la portada, con nombre, logo y datos de contacto reales.",
    "WHT-003": "Declarar el idioma con <html lang=\"es\"> (o el que corresponda) ayuda a accesibilidad y a segmentar por idioma.",
    "WHT-004": "Agregá <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\"> para que la página se adapte al móvil: Google indexa primero la versión móvil.",
    "WHT-005": "Servir el sitio por HTTPS con redirección 301 desde HTTP.",
}


def _own(host: str, own_host: str) -> bool:
    return host == own_host or host.endswith("." + own_host) or own_host.endswith("." + host)


def _external(url: str, own_host: str) -> str:
    """Host externo (no seguro) de una URL, o ''."""
    h = _host(url)
    if not h or _own(h, own_host) or _is_safe(h):
        return ""
    return h


def _stuffed(text: str) -> str:
    words = [w for w in re.findall(r"[^\W\d_]{4,}", (text or "").lower())]
    top = Counter(words).most_common(1)
    if top and top[0][1] >= STUFF_REPEAT:
        return f"«{top[0][0]}» se repite {top[0][1]} veces"
    if len(re.findall(r"[|,;]", text or "")) >= STUFF_SEPARATORS and len(words) > 8:
        return "lista de palabras clave separadas por símbolos"
    return ""


def _jsonld_types(blocks: list[str]):
    """[(tipo, tiene_aggregateRating_o_review)] de cada nodo JSON-LD de primer nivel."""
    out = []

    def walk(node):
        if isinstance(node, list):
            for n in node:
                walk(n)
        elif isinstance(node, dict):
            if "@graph" in node:
                walk(node["@graph"])
            t = node.get("@type")
            for name in (t if isinstance(t, list) else [t]):
                if isinstance(name, str):
                    out.append((name, "aggregateRating" in node or "review" in node))
    for raw in blocks:
        try:
            walk(json.loads(raw))
        except (ValueError, TypeError):
            continue
    return out


def page_signals(em, result: CrawlResult, pages: dict[str, PageRecord], own_host: str, is_alias) -> None:
    content = [p for p in pages.values() if p.is_content_page and not is_alias(p, pages)]
    first = next(iter(pages.values()), None)
    for p in pages.values():       # redirecciones HTTP o meta refresh (la página que redirige no es "de contenido")
        if p.redirect_to and not is_alias(p, pages):
            host = _external(p.redirect_to, own_host)
            if host:
                em.add("ATK-003", p.url, f"redirige ({p.redirect_kind}) a {host}", host)
    site_cjk = bool(first and (first.lang[:2] in ("ja", "zh", "ko") or first.cjk_ratio >= CJK_MIN_RATIO))
    for p in content:
        # ATK-001: contenido spam inyectado
        for label, text in (("title", p.title or ""), ("meta description", p.meta_description or "")):
            m = ATK_SPAM_RE.search(text)
            if m:
                em.add("ATK-001", p.url, f"{label} con «{m.group(0)}»: {text[:80]!r}")
                break
        else:
            if len(p.spam_words) >= 3:
                em.add("ATK-001", p.url, "el texto visible mezcla " + ", ".join(p.spam_words[:5]))
        # ATK-002: palabras clave en japonés en un sitio que no lo usa
        if (not site_cjk and p.lang[:2] not in ("ja", "zh", "ko") and p.cjk_ratio >= CJK_MIN_RATIO
                and p.main_word_count >= CJK_MIN_WORDS):
            em.add("ATK-002", p.url, f"{round(p.cjk_ratio * 100)}% del texto en caracteres CJK, y el sitio no está en ese idioma")
        # ATK-003 / ATK-004: redirecciones desde un script
        for target in p.js_redirects:
            host = _external(target, own_host)
            if host:
                em.add("ATK-003", p.url, f"un script redirige a {host}", host)
        if p.js_referrer_redirect:
            em.add("ATK-004", p.url, "un script redirige según document.referrer y menciona buscadores")
        # ATK-005: código ofuscado
        if p.script_flags:
            em.add("ATK-005", p.url, "script con " + "; ".join(p.script_flags[:3]), p.script_flags[0])
        # ATK-006: iframes ocultos
        hosts = sorted({h for h in (_external(s, own_host) for s in p.hidden_iframes) if h})
        if hosts:
            em.add("ATK-006", p.url, f"iframe oculto hacia {', '.join(hosts[:3])}", hosts[0])
        # ATK-010: canonical hacia otro dominio
        if p.canonical:
            host = _host(p.canonical)
            if host and not _own(host, own_host):
                em.add("ATK-010", p.url, f"canonical apunta a {host}", host)
        # GRY-001: relleno de palabras clave
        for label, text in (("title", p.title or ""), ("meta description", p.meta_description or "")):
            why = _stuffed(text)
            if why:
                em.add("GRY-001", p.url, f"{label}: {why}", label)
        # GRY-002: afiliados sin rel
        if p.affiliate_no_rel:
            em.add("GRY-002", p.url, f"{len(p.affiliate_no_rel)} enlace(s) de afiliado sin rel=sponsored/nofollow",
                   _host(p.affiliate_no_rel[0]))
        # GRY-003: reseñas propias en el schema del negocio
        for name, has_rating in _jsonld_types(p.jsonld):
            if has_rating and SELF_REVIEW_TYPES.match(name):
                em.add("GRY-003", p.url, f"{name} con aggregateRating/review propios en el schema", name)
                break

    # GRY-004: contenido delgado a escala
    thin = [p for p in content if 0 < p.main_word_count < THIN_MAX_WORDS]
    measured = [p for p in content if p.main_word_count > 0]
    if len(thin) >= THIN_MIN_PAGES and measured and len(thin) / len(measured) >= THIN_MIN_SHARE:
        root = first.url if first else thin[0].url
        em.add("GRY-004", root, f"{len(thin)} de {len(measured)} páginas con menos de {THIN_MAX_WORDS} palabras")


def site_signals(em, result: CrawlResult, pages: dict[str, PageRecord], own_host: str, is_alias) -> None:
    content = [p for p in pages.values() if p.is_content_page and not is_alias(p, pages)]
    first = next(iter(pages.values()), None)
    root = first.url if first else result.domain
    if result.robots_blocks_all:
        em.add("ATK-007", result.robots_url or root, "User-agent: * con Disallow: /")
    if first and first.is_content_page and first.noindex:
        em.add("ATK-008", first.url, "la portada tiene noindex")
    ni = [p for p in content if p.noindex]
    if len(content) >= NOINDEX_MIN_PAGES and len(ni) / len(content) >= NOINDEX_MIN_SHARE:
        em.add("ATK-009", root, f"{len(ni)} de {len(content)} páginas con noindex")
    for probe in result.referrer_probe:
        host = _external(probe["location"], own_host)
        if host:
            em.add("ATK-004", probe["url"], f"con visita desde buscador responde {probe['status']} hacia {host}", host)
    s404 = result.soft404
    if s404 and s404.get("status") == 200:
        em.add("TECH-012", s404["url"], "una URL inexistente responde 200 en vez de 404")
    # Buenas prácticas de confianza (solo con rastreo completo de la portada)
    if first and first.is_content_page:
        if urlsplit(first.url).scheme == "http":
            em.add("WHT-005", first.url, "el sitio se sirve por HTTP")
        hrefs = " ".join(f"{h} {t}" for h, t, _ in first.anchors)
        missing = [name for name, rx in TRUST_PATTERNS.items() if not rx.search(hrefs)]
        if missing and len(first.anchors) >= 3:
            em.add("WHT-001", first.url, "la portada no enlaza: " + ", ".join(missing))
        types = {n for n, _ in _jsonld_types(first.jsonld)}
        if not types & {"Organization", "LocalBusiness", "Corporation", "WebSite", "Person"} \
                and not any(SELF_REVIEW_TYPES.match(t) for t in types):
            em.add("WHT-002", first.url, "la portada no tiene datos estructurados de organización o sitio")
        no_lang = [p for p in content if not p.lang]
        if content and len(no_lang) / len(content) >= 0.5:
            em.add("WHT-003", first.url, f"{len(no_lang)} de {len(content)} páginas sin <html lang>")
        no_vp = [p for p in content if not p.has_viewport]
        if content and len(no_vp) / len(content) >= 0.5:
            em.add("WHT-004", first.url, f"{len(no_vp)} de {len(content)} páginas sin meta viewport")


def diff_signals(result: CrawlResult, previous_pages: dict[str, dict], rules, mode: str) -> list[Issue]:
    """Cambios sospechosos frente a la corrida anterior (pestaña Crawl). Solo sitios propios o autorizados.

    Se omite con un rastreo truncado o sin historial suficiente: faltarían URLs y habría falsos positivos.
    """
    from .checks import _Emitter, _is_alias

    em = _Emitter(rules, mode)
    if mode not in ("own", "client") or result.truncated or len(previous_pages) < 10:
        return []
    pages = result.pages
    first = next(iter(pages.values()), None)
    root = first.url if first else result.domain
    new = sorted(u for u, p in pages.items() if u not in previous_pages and p.is_content_page and not _is_alias(p, pages))
    if len(new) >= max(NEW_URLS_MIN, NEW_URLS_SHARE * len(previous_pages)):
        sample = ", ".join(urlsplit(u).path or "/" for u in new[:4])
        em.add("ATK-011", root, f"{len(new)} URLs nuevas desde la corrida anterior ({len(previous_pages)} antes); ej.: {sample}")
    common = [(u, previous_pages[u]) for u, p in pages.items() if u in previous_pages and p.is_content_page
              and str(previous_pages[u].get("status")) == "200" and (previous_pages[u].get("title") or "").strip()]
    changed = [u for u, prev in common if (pages[u].title or "").strip() != prev["title"].strip()]
    if len(common) >= CHANGED_MIN_COMMON and len(changed) / len(common) >= CHANGED_SHARE:
        em.add("ATK-012", root, f"cambió el title de {len(changed)} de {len(common)} páginas")
    was_ok = [u for u, prev in previous_pages.items() if str(prev.get("status")) == "200"]
    lost = [u for u in was_ok if u in pages and pages[u].status in (404, 410) or (u in pages and pages[u].status >= 500)]
    if was_ok and len(lost) >= max(LOST_MIN, LOST_SHARE * len(was_ok)):
        em.add("ATK-013", root, f"{len(lost)} de {len(was_ok)} páginas que respondían 200 ahora fallan")
    return em.issues
