"""GEO (optimización para buscadores con IA): solo lo que se puede verificar en el propio sitio.

Qué hace y qué NO hace (ver docs/GEO.md):
- Lee robots.txt y dice qué bots de IA pueden entrar (buscadores vs. entrenamiento).
- Detecta barreras técnicas reales: contenido que solo existe con JavaScript, nosnippet, falta de autor/fechas
  y de `sameAs` en el schema, páginas largas sin subtítulos.
- NO mide si una IA te cita (eso exige APIs pagas o prueba manual) y NO inventa reglas sin respaldo:
  Google indica que GEO es parte del SEO, que no hace falta un marcado especial ni llms.txt.
"""

from __future__ import annotations

import json
import re
from urllib.robotparser import RobotFileParser

from .models import CrawlResult, PageRecord

# (token, empresa, rol, nota). rol: buscador = aparece en respuestas con enlace; entrenamiento = uso para entrenar
# modelos; usuario = lo dispara una persona desde el chat (puede ignorar robots.txt).
AI_BOTS = [
    ("Googlebot", "Google", "buscador", "Alimenta Búsqueda de Google y sus resúmenes con IA."),
    ("OAI-SearchBot", "OpenAI", "buscador", "Si lo bloqueás, tu sitio no aparece en las respuestas de búsqueda de ChatGPT."),
    ("Claude-SearchBot", "Anthropic", "buscador", "Si lo bloqueás, tu sitio puede quedar fuera de los resultados de búsqueda de Claude."),
    ("PerplexityBot", "Perplexity", "buscador", "Si lo bloqueás, tu sitio no aparece en las respuestas de Perplexity."),
    ("GPTBot", "OpenAI", "entrenamiento", "Entrenamiento de modelos. Bloquearlo es una decisión de negocio, no un error."),
    ("ClaudeBot", "Anthropic", "entrenamiento", "Entrenamiento de modelos. Bloquearlo es una decisión de negocio, no un error."),
    ("Google-Extended", "Google", "entrenamiento", "Controla el uso en Gemini; no cambia el posicionamiento en Búsqueda."),
    ("CCBot", "Common Crawl", "entrenamiento", "Corpus público usado por muchos modelos."),
    ("ChatGPT-User", "OpenAI", "usuario", "Lo dispara una persona desde ChatGPT; robots.txt puede no aplicarse."),
    ("Claude-User", "Anthropic", "usuario", "Lo dispara una persona desde Claude."),
    ("Perplexity-User", "Perplexity", "usuario", "Lo dispara una persona; en general no respeta robots.txt."),
]
SEARCH_BOTS = [b[0] for b in AI_BOTS if b[2] == "buscador" and b[0] != "Googlebot"]

LATE_ANSWER_WORDS = 90
LONG_WORDS = 600            # desde acá una página debería tener subtítulos
NOSNIPPET_RE = re.compile(r"(?:^|[\s,])(nosnippet|max-snippet\s*:\s*0)(?:$|[\s,])", re.I)
ARTICLE_RE = re.compile(r"^(Article|BlogPosting|NewsArticle|TechArticle)$")
ORG_RE = re.compile(r"^(Organization|LocalBusiness|Corporation|Store|Restaurant|ProfessionalService)$")

RECOMMENDATIONS = {
    "GEO-001": "Los buscadores con IA (ChatGPT, Claude, Perplexity) no pueden leer tu sitio, así que no te mencionan con enlace. Si no fue una decisión, quitá el Disallow de esos bots en robots.txt. Bloquear los bots de entrenamiento (GPTBot, ClaudeBot) es aparte y no afecta esto.",
    "GEO-002": "El texto principal de la portada solo aparece al ejecutar JavaScript. Muchos rastreadores de IA no lo ejecutan. Pasá el contenido clave a HTML del servidor (SSR, prerender o plantilla) para que exista sin JavaScript.",
    "GEO-003": "La página tiene nosnippet o max-snippet:0: ni Google ni las respuestas con IA pueden mostrar extractos de ella. Si no es intencional, quitá esa directiva.",
    "GEO-004": "Los artículos sin autor ni fecha de publicación/actualización dan menos señales de confianza y frescura. Agregá autor visible y datePublished/dateModified (en la página y en el schema Article).",
    "GEO-005": "La Organization de la portada no declara sameAs. Agregá los perfiles oficiales (LinkedIn, Instagram, Google Business, etc.) para que se te reconozca como la misma entidad en toda la web.",
    "GEO-006": "Página larga sin subtítulos (H2/H3). Estructurarla en secciones que respondan una pregunta cada una facilita la lectura y que se cite un fragmento puntual.",
}


def _jsonld_nodes(blocks: list[str]) -> list[dict]:
    out: list[dict] = []

    def walk(node):
        if isinstance(node, list):
            for n in node:
                walk(n)
        elif isinstance(node, dict):
            if "@graph" in node:
                walk(node["@graph"])
            out.append(node)
    for raw in blocks:
        try:
            walk(json.loads(raw))
        except (ValueError, TypeError):
            continue
    return out


def _types(node: dict) -> list[str]:
    t = node.get("@type")
    return [x for x in (t if isinstance(t, list) else [t]) if isinstance(x, str)]


def ai_bot_matrix(result: CrawlResult) -> list[dict]:
    """[{bot, empresa, rol, estado, nota}] según robots.txt. estado: permitido | bloqueado | parcial | sin robots.txt."""
    text = result.robots_text
    out = []
    if not text:
        for token, vendor, role, note in AI_BOTS:
            out.append({"bot": token, "empresa": vendor, "rol": role, "estado": "sin robots.txt", "nota": note})
        return out
    parser = RobotFileParser()
    parser.parse(text.splitlines())
    base = result.robots_url.rsplit("/robots.txt", 1)[0] or f"https://{result.domain}"
    sample = [u for u, p in list(result.pages.items())[:200] if p.is_content_page][:25]
    for token, vendor, role, note in AI_BOTS:
        home = parser.can_fetch(token, base + "/")
        if not home:
            estado = "bloqueado"
        elif sample and not all(parser.can_fetch(token, u) for u in sample):
            estado = "parcial"
        else:
            estado = "permitido"
        out.append({"bot": token, "empresa": vendor, "rol": role, "estado": estado, "nota": note})
    return out


def geo_signals(em, result: CrawlResult, pages: dict[str, PageRecord], is_alias) -> None:
    """Emite las reglas GEO-*. Solo sitios propios o autorizados (las reglas filtran por modo)."""
    content = [p for p in pages.values() if p.is_content_page and not is_alias(p, pages)]
    first = next(iter(pages.values()), None)
    root = first.url if first else result.domain

    blocked = [r["bot"] for r in result.ai_bots if r["bot"] in SEARCH_BOTS and r["estado"] == "bloqueado"]
    if blocked:
        em.add("GEO-001", result.robots_url or root, "robots.txt bloquea: " + ", ".join(blocked))

    if first and first.is_content_page and first.rendered_only:
        em.add("GEO-002", first.url,
               f"sin JavaScript la portada tiene {first.raw_word_count} palabras; con JavaScript, {first.main_word_count}")

    for p in content:
        if NOSNIPPET_RE.search(f"{p.meta_robots} {p.x_robots_tag}"):
            em.add("GEO-003", p.url, "directiva nosnippet / max-snippet:0")

    for p in content:
        for node in _jsonld_nodes(p.jsonld):
            if any(ARTICLE_RE.match(t) for t in _types(node)):
                miss = []
                if not node.get("author"):
                    miss.append("author")
                if not node.get("datePublished"):
                    miss.append("datePublished")
                if not node.get("dateModified"):
                    miss.append("dateModified")
                if miss:
                    em.add("GEO-004", p.url, "Article sin " + ", ".join(miss))
                break

    if first and first.is_content_page:
        for node in _jsonld_nodes(first.jsonld):
            if any(ORG_RE.match(t) for t in _types(node)) and not node.get("sameAs"):
                em.add("GEO-005", first.url, "Organization sin sameAs")
                break

    for p in content:
        if p.main_word_count >= 300 and p.first_para_words > LATE_ANSWER_WORDS:
            em.add("GEO-007", p.url, f"el primer párrafo tiene {p.first_para_words} palabras")

    names: dict[str, str] = {}
    phones: dict[str, str] = {}
    for p in content:
        for node in _jsonld_nodes(p.jsonld):
            if any(ORG_RE.match(t) for t in _types(node)):
                n = " ".join(str(node.get("name", "")).split())
                if n:
                    names.setdefault(n.casefold(), n)
                ph = re.sub(r"\D", "", str(node.get("telephone", "")))
                if len(ph) >= 7:
                    phones.setdefault(ph[-8:], ph)
    if len(names) > 1:
        em.add("GEO-008", root, "nombres distintos en el schema: " + " / ".join(list(names.values())[:3]))
    elif len(phones) > 1:
        em.add("GEO-008", root, "teléfonos distintos en el schema: " + " / ".join(list(phones.values())[:3]))
    elif first and first.is_content_page and len(names) == 1:
        nm = next(iter(names))
        seen = " ".join([first.title or "", first.h1_text, first.og_site_name]).casefold()
        toks = [t for t in re.findall(r"\w+", nm) if len(t) > 2]
        if toks and not any(t in seen for t in toks):
            em.add("GEO-008", first.url, f"el schema dice «{names[nm]}» y ni el título, ni el H1 ni og:site_name lo mencionan")

    for p in content:
        if p.main_word_count >= LONG_WORDS and p.subheading_count == 0:
            em.add("GEO-006", p.url, f"{p.main_word_count} palabras sin H2/H3")
