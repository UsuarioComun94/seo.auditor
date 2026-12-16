"""Extracción de datos SEO desde HTML, solo con la biblioteca estándar."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

from .urls import resolve

_REFRESH_RE = re.compile(
    r"^\s*(\d+(?:\.\d+)?)\s*[;,]?\s*(?:url\s*=\s*)?['\"]?(.*?)['\"]?\s*$", re.IGNORECASE
)
_PIXEL_HOST_RE = re.compile(
    r"facebook\.com/tr[/?]|google-analytics\.com|googletagmanager\.com|doubleclick\.net|bat\.bing\.com|"
    r"px\.ads\.linkedin\.com|analytics\.twitter\.com|ct\.pinterest\.com|analytics\.tiktok\.com", re.I)
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
_SKIP_TEXT = {"script", "style", "noscript", "template", "head", "title"}
_BOILERPLATE = {"nav", "header", "footer", "aside"}
_WORD_RE = re.compile(r"[^\W_]{2,}", re.UNICODE)
# Estilos en línea que ocultan contenido a las personas (señal, no prueba: los menús y modales también lo usan)
_HIDING_STYLE_RE = re.compile(
    r"display:none|visibility:hidden|font-size:0(?![\d.])|opacity:0(?![\d.])|text-indent:-\d{3,}"
    r"|(?:left|top|right|bottom):-\d{3,}|clip:rect\(0|(?:width|height):0(?:px)?;[^\"]*overflow:hidden"
    r"|overflow:hidden;[^\"]*(?:width|height):0(?:px)?(?![\d.])")
# Señales de compromiso del sitio (ataques). Son patrones, no pruebas: ver docs/RISK.md.
_OBFUSCATION = (
    ("eval(atob(...))", re.compile(r"eval\s*\(\s*(?:window\.)?atob\s*\(")),
    ("código empaquetado (p,a,c,k,e,d)", re.compile(r"eval\s*\(\s*function\s*\(\s*p\s*,\s*a\s*,\s*c\s*,\s*k\s*,\s*e\s*,\s*[dr]\s*\)")),
    ("String.fromCharCode con decenas de números", re.compile(r"String\.fromCharCode\s*\((?:\s*\d+\s*,){15,}")),
    ("document.write(unescape(...))", re.compile(r"document\.write\s*\(\s*unescape\s*\(")),
    ("cadena hexadecimal larga (\\x..)", re.compile(r"(?:\\x[0-9a-fA-F]{2}){40,}")),
)
_JS_REDIRECT = (
    re.compile(r"\blocation(?:\.href)?\s*=\s*['\"](https?://[^'\"\s]+)['\"]", re.I),
    re.compile(r"\blocation\.(?:replace|assign)\s*\(\s*['\"](https?://[^'\"\s]+)['\"]", re.I),
)
_REFERRER_RE = re.compile(r"document\.referrer", re.I)
_SEARCH_ENGINES_RE = re.compile(r"google|bing|yahoo|duckduckgo|yandex|baidu", re.I)
_AFFILIATE_RE = re.compile(
    r"amazon\.[a-z.]+/[^\s]*[?&]tag=|clickbank\.net|shareasale\.com|awin1\.com|sjv\.io|tkqlhce\.com|jdoqocy\.com"
    r"|anrdoezrs\.net|kqzyfj\.com|go\.skimresources|hotmart\.com|[?&](?:aff|affid|aff_id|affiliate|affiliate_id)=", re.I)
# Palabras que casi no tienen uso legítimo fuera de sitios de ese rubro (sirven para detectar contenido inyectado)
SPAM_WORDS = frozenset({"viagra", "cialis", "levitra", "sildenafil", "tadalafil", "porn", "porno", "xxx", "casino",
                        "poker", "escort", "payday", "bet365", "hentai"})
_CJK_RE = re.compile("[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")
_MAX_SCRIPT_CHARS = 60000
_RESOURCE_TAGS = {"script": "src", "iframe": "src", "source": "src", "video": "src", "audio": "src", "embed": "src"}


@dataclass
class ParsedPage:
    title: str | None = None
    meta_description: str | None = None
    meta_robots: str = ""
    canonical: str | None = None
    h1_count: int = 0
    subheading_count: int = 0
    heading_levels: list = field(default_factory=list)   # nivel de cada H1..H6 en orden (tope 200)
    images: list[dict] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    resources: list[str] = field(default_factory=list)
    hreflang: list[tuple[str, str]] = field(default_factory=list)
    jsonld: list[str] = field(default_factory=list)
    refresh_url: str = ""
    # Señales de riesgo (fase 5). Solo se ve el CSS en línea y el atributo hidden: el CSS externo no se evalúa.
    hidden_text: str = ""
    anchors: list = field(default_factory=list)      # (href absoluto, texto, oculto)
    main_words: list = field(default_factory=list)   # texto visible principal (sin nav/header/footer/aside)
    # Señales de compromiso del sitio y buenas prácticas
    lang: str = ""
    has_viewport: bool = False
    og_title: bool = False
    og_image: bool = False
    og_site_name: str = ""
    h1_text: str = ""
    first_para_words: int = 0       # palabras del primer párrafo de 8+ palabras después del H1 (fuera de menús y pies)
    script_flags: list = field(default_factory=list)       # patrones de ofuscación en scripts en línea
    js_redirects: list = field(default_factory=list)       # redirecciones JS a URLs absolutas
    js_referrer_redirect: bool = False                     # redirección que depende de document.referrer + buscador
    hidden_iframes: list = field(default_factory=list)     # src de iframes ocultos o de 0-2 px
    visible_iframes: list = field(default_factory=list)    # src de iframes visibles (tope 10)
    affiliate_no_rel: list = field(default_factory=list)   # enlaces de afiliado sin rel sponsored/nofollow
    cjk_ratio: float = 0.0
    spam_words: list = field(default_factory=list)


def hides_content(style: str) -> bool:
    return bool(_HIDING_STYLE_RE.search("".join((style or "").lower().split())))


class _Extractor(HTMLParser):
    def __init__(self, base_url: str):
        super().__init__(convert_charrefs=True)
        self.base = base_url
        self.out = ParsedPage()
        self._in_title = False
        self._in_jsonld = False
        self._in_h1 = False
        self._p_count: int | None = None
        self._stack: list[tuple[str, bool, bool, bool]] = []   # (tag, oculto, salta texto, boilerplate)
        self._anchor: list | None = None                         # [href, [texto], oculto] del <a> abierto
        self._hidden_parts: list[str] = []
        self._in_script = False
        self._script_buf: list[str] = []
        self._script_chars = 0

    def _abs(self, href: str | None) -> str | None:
        return resolve(self.base, href) if href else None

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v if v is not None else "") for k, v in attrs}
        out = self.out
        if tag not in _VOID:
            parent = self._stack[-1] if self._stack else ("", False, False, False)
            self._stack.append((tag,
                                parent[1] or "hidden" in a or hides_content(a.get("style", "")),
                                parent[2] or tag in _SKIP_TEXT,
                                parent[3] or tag in _BOILERPLATE))
        if tag == "base" and a.get("href"):
            resolved = resolve(self.base, a["href"])
            if resolved:
                self.base = resolved
        elif tag == "html" and a.get("lang") and not out.lang:
            out.lang = a["lang"].strip().lower()[:12]
        elif tag == "iframe":
            src = self._abs(a.get("src"))
            tiny = any(re.fullmatch(r"\s*[0-2](?:px)?\s*", a.get(k, "x")) for k in ("width", "height"))
            if src and (self._stack[-1][1] or tiny):
                out.hidden_iframes.append(src)
            if src and not (self._stack[-1][1] or tiny) and len(out.visible_iframes) < 10:
                label = (a.get("title", "") + " " + a.get("aria-label", "")).lower()
                if "gstatic.com/atari/embeds" in src and re.search(r"insertad|incrust|embed|personaliz|custom", label):
                    src += "#sites-embed"        # código incrustado por la persona en Google Sites (no un marco interno de Sites)
                out.visible_iframes.append(src)
            if src:
                out.resources.append(src)
        elif tag == "title":
            if out.title is None:
                out.title = ""
            self._in_title = True
        elif tag == "meta":
            name = a.get("name", "").lower()
            if name == "description" and out.meta_description is None:
                out.meta_description = a.get("content", "")
            elif name == "viewport":
                out.has_viewport = True
            elif a.get("property", "").lower() == "og:title" and a.get("content", "").strip():
                out.og_title = True
            elif a.get("property", "").lower() == "og:site_name" and not out.og_site_name:
                out.og_site_name = a.get("content", "").strip()[:120]
            elif a.get("property", "").lower() == "og:image" and a.get("content", "").strip():
                out.og_image = True
            elif name == "robots":
                out.meta_robots = (out.meta_robots + " " + a.get("content", "")).strip()
            elif a.get("http-equiv", "").lower() == "refresh":
                m = _REFRESH_RE.match(a.get("content", ""))
                if m and m.group(2) and not out.refresh_url:
                    target = self._abs(m.group(2))
                    if target:
                        out.refresh_url = target
        elif tag == "link":
            rel = a.get("rel", "").lower().split()
            href = a.get("href")
            if "canonical" in rel and href and out.canonical is None:
                out.canonical = self._abs(href) or href
            elif "alternate" in rel and a.get("hreflang") and href:
                target = self._abs(href)
                if target:
                    out.hreflang.append((a["hreflang"], target))
            elif href and not {"canonical", "alternate", "dns-prefetch", "preconnect"} & set(rel):
                target = self._abs(href)
                if target:
                    out.resources.append(target)
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            if len(out.heading_levels) < 200:
                out.heading_levels.append(int(tag[1]))
            if tag == "h1":
                out.h1_count += 1
                if out.h1_count == 1:
                    self._in_h1 = True
            elif tag in ("h2", "h3"):
                out.subheading_count += 1
        elif tag == "p":
            top = self._stack[-1] if self._stack else ("", False, False, False)
            if out.h1_count and not out.first_para_words and not top[1] and not top[3]:
                self._p_count = 0
        elif tag == "a":
            target = self._abs(a.get("href"))
            if target:
                out.links.append(target)
                self._anchor = [target, [], self._stack[-1][1]]
                rel = a.get("rel", "").lower().split()
                if _AFFILIATE_RE.search(target) and not {"sponsored", "nofollow"} & set(rel) and len(out.affiliate_no_rel) < 20:
                    out.affiliate_no_rel.append(target)
        elif tag == "img":
            src = self._abs(a.get("src"))
            if src:
                # Píxeles de seguimiento (dentro de <noscript>, de 1x1 o de un servicio de métricas) no son contenido:
                # exigirles alt daría falsos positivos.
                tracker = (self._stack[-1][2] or _PIXEL_HOST_RE.search(src)
                           or any(re.fullmatch(r"\s*[01](?:px)?\s*", a.get(k, "x")) for k in ("width", "height")))
                if not tracker:
                    out.images.append({"src": src, "has_alt": "alt" in a, "has_dims": bool(a.get("width") and a.get("height"))})
                out.resources.append(src)
        elif tag in _RESOURCE_TAGS:
            target = self._abs(a.get(_RESOURCE_TAGS[tag]))
            if target:
                out.resources.append(target)
            if tag == "script" and a.get("type", "").lower() == "application/ld+json":
                self._in_jsonld = True
                out.jsonld.append("")
            elif tag == "script" and not a.get("src"):
                self._in_script = True

    def handle_endtag(self, tag):
        if tag == "a" and self._anchor is not None:
            href, parts, hidden = self._anchor
            self.out.anchors.append((href, " ".join(" ".join(parts).split())[:120], hidden))
            self._anchor = None
        for i in range(len(self._stack) - 1, -1, -1):      # HTML roto: se cierra hasta la etiqueta que coincide
            if self._stack[i][0] == tag:
                del self._stack[i:]
                break
        if tag == "h1":
            self._in_h1 = False
        elif tag == "p" and self._p_count is not None:
            if self._p_count >= 8:
                self.out.first_para_words = self._p_count
            self._p_count = None
        if tag == "title":
            self._in_title = False
        elif tag == "script":
            self._in_jsonld = False
            self._in_script = False

    def handle_data(self, data):
        if self._in_script and self._script_chars < _MAX_SCRIPT_CHARS:
            self._script_buf.append(data)
            self._script_chars += len(data)
        if self._stack and not self._stack[-1][2]:
            _, hidden, _, boiler = self._stack[-1]
            if self._anchor is not None:
                self._anchor[1].append(data)
            if hidden:
                self._hidden_parts.append(data)
            elif not boiler:
                found = _WORD_RE.findall(data)
                self.out.main_words.extend(w.lower() for w in found)
                if self._p_count is not None:
                    self._p_count += len(found)
                if self._in_h1 and len(self.out.h1_text) < 200:
                    self.out.h1_text = (self.out.h1_text + " " + data).strip()
        if self._in_title and self.out.title is not None:
            self.out.title += data
        if self._in_jsonld and self.out.jsonld:
            self.out.jsonld[-1] += data


def _scan_scripts(page: ParsedPage, code: str) -> None:
    if not code:
        return
    page.script_flags = [name for name, rx in _OBFUSCATION if rx.search(code)]
    found: list[str] = []
    for rx in _JS_REDIRECT:
        found += rx.findall(code)
    page.js_redirects = sorted(set(found))[:10]
    page.js_referrer_redirect = bool(found or "location" in code) and bool(
        _REFERRER_RE.search(code) and _SEARCH_ENGINES_RE.search(code) and re.search(r"\blocation\b", code))


def parse_html(html: str, base_url: str) -> ParsedPage:
    parser = _Extractor(base_url)
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # HTML roto: nos quedamos con lo que se alcanzó a extraer
        pass
    page = parser.out
    _scan_scripts(page, "\n".join(parser._script_buf))
    text = "".join(page.main_words)
    page.cjk_ratio = round(len(_CJK_RE.findall(text)) / len(text), 3) if text else 0.0
    page.spam_words = sorted(SPAM_WORDS & set(page.main_words))
    page.hidden_text = " ".join(" ".join(parser._hidden_parts).split())
    if page.title is not None:
        page.title = " ".join(page.title.split())
    if page.meta_description is not None:
        page.meta_description = page.meta_description.strip()
    return page
