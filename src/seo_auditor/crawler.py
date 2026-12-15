"""Crawler: robots.txt, sitemap, BFS por enlaces internos, redirecciones y enlaces externos."""

from __future__ import annotations

import secrets

from collections import deque
from datetime import datetime, timezone
from urllib.robotparser import RobotFileParser
from urllib.parse import urlsplit

# defusedxml: los sitemaps de sitios ajenos son entrada no confiable (XML bombs, entidades externas)
import defusedxml.ElementTree as ET
from defusedxml.common import DefusedXmlException

from .config import ClientConfig
from .fetcher import DEFAULT_USER_AGENT, Fetcher, is_public_host
from .models import CrawlResult, PageRecord
from .parser import parse_html
from .render import RenderUnavailable, Renderer
from .platform import JS_RENDERED_PLATFORMS, detect_platform
from .urls import Scope, normalize_url, resolve

MAX_EXTERNAL_CHECKS = 200
MAX_SITEMAPS = 20


def _blocks_everything(robots_txt: str) -> bool:
    """True si robots.txt prohíbe todo ('Disallow: /') para el grupo de todos los bots (User-agent: *)."""
    star, blocked = False, False
    for raw in robots_txt.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, value = (x.strip() for x in line.split(":", 1))
        key = key.lower()
        if key == "user-agent":
            star = value == "*"
        elif star and key == "disallow" and value == "/":
            blocked = True
        elif star and key == "allow" and value in ("/", ""):
            if value == "/":
                return False
    return blocked


class CrawlAbort(RuntimeError):
    """El crawl no puede ni debe continuar (por ejemplo, robots.txt inaccesible en modo competitor)."""


CLOAK_SAMPLE = 30
REFERRER_SAMPLE = 5
BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
GOOGLEBOT_UA = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Crawler:
    def __init__(self, cfg: ClientConfig, fetcher: Fetcher | None = None, log=lambda msg: None,
                 renderer: Renderer | None = None):
        self.cfg = cfg
        self.scope = Scope(cfg.domain)
        self.fetcher = fetcher or Fetcher(cfg.crawl.user_agent, cfg.crawl.delay_seconds)
        self.log = log
        self.renderer = renderer if renderer is not None else (
            Renderer(cfg.crawl.user_agent or DEFAULT_USER_AGENT) if cfg.crawl.render_js else None)
        self.auto_render_off = False
        self.rendered_pages = 0
        self.render_failures = 0
        self.robots = RobotFileParser()
        self.robots_loaded = False
        self.result = CrawlResult(name=cfg.name, domain=cfg.domain, mode=cfg.mode)

    # ---------- robots.txt ----------
    def _load_robots(self) -> None:
        url = self.cfg.crawl.robots_url or f"{self.scope.origin}/robots.txt"
        self.result.robots_url = url
        res = self.fetcher.get(url)
        self.result.robots_status = res.status
        if res.status == 200 and res.text is not None:
            self.robots.parse(res.text.splitlines())
            self.robots_loaded = True
            self.result.robots_blocks_all = _blocks_everything(res.text)
            self.result.robots_text = res.text[:50000]
            return
        unreachable = res.status == 0 or res.status >= 500
        if unreachable and self.cfg.mode == "competitor":
            # Conservador: sin robots.txt confiable no se rastrea un sitio ajeno.
            raise CrawlAbort(f"robots.txt no disponible ({res.status or res.error}); no se rastrea un sitio ajeno")
        if unreachable:
            self.result.notes.append(f"robots.txt no disponible ({res.status or res.error}); se asume todo permitido")

    def _blocked(self, url: str) -> bool:
        return self.robots_loaded and not self.robots.can_fetch(self.fetcher.robots_token, url)

    # ---------- sitemap ----------
    def _sitemap_candidates(self) -> list[str]:
        found = list(self.robots.site_maps() or []) if self.robots_loaded else []
        if not found:
            found = [self.scope.origin + self.scope.prefix + "sitemap.xml"]
        return [normalize_url(u) for u in found]

    def _read_sitemaps(self) -> list[str]:
        urls: list[str] = []
        queue = deque(self._sitemap_candidates())
        seen: set[str] = set()
        while queue and len(seen) < MAX_SITEMAPS:
            sm = queue.popleft()
            if sm in seen:
                continue
            seen.add(sm)
            # Un sitio ajeno controla robots.txt y los índices de sitemap: no se sigue a otros hosts
            # (evita SSRF hacia redes internas y rastreo fuera del dominio).
            if not self.scope.same_host(sm):
                self.result.notes.append("sitemap en otro host (ignorado)")
                continue
            res = self.fetcher.get(sm)
            if res.status != 200 or not res.text:
                self.result.notes.append(f"sitemap no disponible: {sm} ({res.status or res.error})")
                continue
            try:
                root = ET.fromstring(res.text)
            except (ET.ParseError, DefusedXmlException):
                self.result.notes.append(f"sitemap inválido o no permitido (XML): {sm}")
                continue
            is_index = root.tag.lower().endswith("sitemapindex")
            for loc in root.iter():
                if loc.tag.lower().endswith("}loc") or loc.tag.lower() == "loc":
                    value = (loc.text or "").strip()
                    if not value:
                        continue
                    target = normalize_url(value)
                    if is_index:
                        queue.append(target)
                    else:
                        urls.append(target)
                        parent = next((u for u in root.iter() if loc in list(u)), None)
                        if parent is not None and any(c.tag.lower().endswith("lastmod") and (c.text or "").strip() for c in parent):
                            self.result.sitemap_lastmod += 1
        in_scope = [u for u in dict.fromkeys(urls) if self.scope.contains(u)]
        dropped = len(set(urls)) - len(in_scope)
        if dropped:
            self.result.notes.append(f"{dropped} URLs del sitemap fuera del alcance del dominio (ignoradas)")
        return in_scope

    # ---------- fetch de una página ----------
    def _fetch_page(self, url: str, depth: int, discovered_from: str) -> PageRecord:
        rec = PageRecord(url=url, depth=depth, discovered_from=discovered_from)
        res = self.fetcher.get(url)
        rec.status = res.status
        rec.error = res.error
        rec.response_ms = res.elapsed_ms
        rec.content_type = res.headers.get("content-type", "")
        rec.x_robots_tag = res.headers.get("x-robots-tag", "")
        rec.content_encoding = res.headers.get("content-encoding", "").lower()
        rec.hsts = "strict-transport-security" in res.headers
        rec.html_bytes = len(res.text.encode("utf-8", "ignore")) if res.text else 0
        if 300 <= res.status < 400 and res.headers.get("location"):
            target = resolve(url, res.headers["location"])
            if target:
                rec.redirect_to, rec.redirect_kind = target, "http"
        ctype = rec.content_type.lower()
        rec.is_html = res.text is not None and ("html" in ctype)
        if url == self.scope.root and res.status == 200 and res.text:
            self.result.platform = detect_platform(url, res.headers, res.text)
        html = res.text
        if (not self.renderer and not self.auto_render_off and self.result.platform in JS_RENDERED_PLATFORMS
                and url == self.scope.root):
            self.renderer = Renderer(self.cfg.crawl.user_agent or DEFAULT_USER_AGENT)
            self.result.notes.append("la plataforma arma el contenido con JavaScript: se activó el renderizado automáticamente")
        if self.renderer and rec.is_html and res.status == 200 and res.text:
            self.fetcher._wait()                 # el render es otro pedido: misma pausa de cortesía
            self.fetcher.requests_made += 1
            try:
                rendered = self.renderer.render(url)
            except RenderUnavailable as exc:
                self.result.notes.append(f"render_js pedido pero no disponible: {exc}; se usa el HTML crudo")
                self.renderer = None
                self.auto_render_off = True
                rendered = None
            if rendered:
                html = rendered
                self.rendered_pages += 1
            elif self.renderer:
                self.render_failures += 1
        if rec.is_html and res.status == 200 and html:
            parsed = parse_html(html, url)
            rec.title = parsed.title
            rec.meta_description = parsed.meta_description
            rec.meta_robots = parsed.meta_robots
            rec.canonical = parsed.canonical
            rec.h1_count = parsed.h1_count
            rec.images = parsed.images
            rec.links = parsed.links
            rec.resources = parsed.resources
            rec.hreflang = parsed.hreflang
            rec.jsonld = parsed.jsonld
            rec.hidden_text = parsed.hidden_text[:5000]
            rec.anchors = parsed.anchors[:300]
            rec.main_word_count = len(parsed.main_words)
            if html is not res.text and url == self.scope.root and res.text:
                raw = len(parse_html(res.text, url).main_words)
                rec.raw_word_count = raw
                rec.rendered_only = raw < 40 and rec.main_word_count >= 150 and rec.main_word_count >= 3 * max(raw, 1)
            rec.main_words = frozenset(parsed.main_words[:600])
            for attr in ("lang", "has_viewport", "script_flags", "js_redirects", "js_referrer_redirect",
                         "hidden_iframes", "affiliate_no_rel", "cjk_ratio", "spam_words", "subheading_count", "visible_iframes", "heading_levels",
                         "first_para_words", "h1_text", "og_site_name"):
                setattr(rec, attr, getattr(parsed, attr))
            rec.has_og = parsed.og_title and parsed.og_image
            if parsed.refresh_url:
                rec.redirect_to, rec.redirect_kind = parsed.refresh_url, "meta"
        return rec

    # ---------- crawl principal ----------
    def run(self) -> CrawlResult:
        r = self.result
        r.started_at = _now()
        respect = self.cfg.crawl.respect_robots
        max_urls = self.cfg.crawl.max_urls

        self._load_robots()
        if r.robots_blocks_all and respect and self.cfg.mode in ("own", "client"):
            # Un "Disallow: /" en tu propio sitio es justo lo que hay que ver (error, sitio de pruebas o sabotaje):
            # si se respetara, la auditoría no vería nada y daría un puntaje engañoso. Solo en sitios propios o autorizados.
            respect = False
            r.notes.append("robots.txt bloquea todo el sitio a todos los bots; se rastreó igual porque es un sitio propio o autorizado")
        if self.cfg.mode in ("own", "client") and self.scope.origin.startswith("https://"):
            r.cert_days = cert_days_left(urlsplit(self.scope.origin).hostname or "")
        sitemap_urls = self._read_sitemaps()
        r.sitemap_urls = sitemap_urls
        sitemap_set = set(sitemap_urls)

        queue: deque[tuple[str, int, str]] = deque()
        queued: set[str] = set()

        def enqueue(url: str, depth: int, source: str) -> None:
            if url in queued or not self.scope.contains(url):
                return
            queued.add(url)
            queue.append((url, depth, source))

        enqueue(self.scope.root, 0, "")
        for u in sitemap_urls:
            enqueue(u, 0, "sitemap")

        while queue:
            url, depth, source = queue.popleft()
            if self._blocked(url):
                r.blocked_links.setdefault(url, set())
                if respect:
                    if source and source != "sitemap":
                        r.blocked_links[url].add(source)
                    continue
            if len(r.pages) >= max_urls:
                r.truncated = True
                break
            rec = self._fetch_page(url, depth, source)
            rec.in_sitemap = url in sitemap_set
            r.pages[url] = rec
            self.log(f"[{len(r.pages)}] {rec.status or 'ERR'} {url}")

            for link in rec.links:
                if self.scope.contains(link):
                    if self._blocked(link):
                        r.blocked_links.setdefault(link, set()).add(url)
                        if respect:
                            continue
                    enqueue(link, depth + 1, url)
            if rec.canonical:
                canon = normalize_url(rec.canonical)
                if self.scope.contains(canon):
                    enqueue(canon, depth + 1, url)
            if rec.redirect_to and self.scope.contains(rec.redirect_to):
                enqueue(rec.redirect_to, depth + 1, url)

        if self.renderer:
            self.renderer.close()
            r.notes.append(f"JavaScript renderizado en {self.rendered_pages} páginas"
                           + (f" ({self.render_failures} fallaron y usaron el HTML crudo)" if self.render_failures else ""))
        if self.cfg.crawl.compare_googlebot_ua and self.cfg.mode in ("own", "client"):
            self._compare_user_agents()
        if not r.pages:
            r.notes.append("no se rastreó ninguna página: el sitio no respondió o robots.txt lo bloquea")
        if self.cfg.mode in ("own", "client"):
            self._probe_soft_404()
            self._probe_search_referrer()
            self._probe_variants()
        if self.cfg.mode != "competitor":
            self._check_externals()
        r.finished_at = _now()
        return r

    # ---------- sondeos de sitios propios o autorizados ----------
    def _probe_variants(self) -> None:
        """Pide el host alternativo (www / sin www) y la misma página con/sin barra final: si ambos responden 200 sin redirigir
        ni declarar canonical, Google ve contenido duplicado. Son 2 pedidos en total."""
        r = self.result
        host = urlsplit(self.scope.origin).hostname or ""
        alt = host[4:] if host.startswith("www.") else ("www." + host if host.count(".") == 1 else "")
        if alt and urlsplit(self.scope.origin).port is None and is_public_host(alt):
            res = self.fetcher.get(f"{self.scope.scheme}://{alt}/", read_body=False)
            r.host_variant = {"url": f"{self.scope.scheme}://{alt}/", "status": res.status, "location": res.headers.get("location", "")}
        def ok(p: PageRecord) -> bool:
            parts = urlsplit(p.url)
            last = parts.path.rstrip("/").rsplit("/", 1)[-1]
            return p.is_content_page and p.url != self.scope.root and not parts.query and parts.path != "/" and "." not in last

        sample = next((p for p in r.pages.values() if ok(p)), None)
        if sample is not None:
            path = urlsplit(sample.url).path
            other = sample.url.replace(path, path.rstrip("/") if path.endswith("/") else path + "/", 1)
            if other != sample.url:
                res = self.fetcher.get(other)
                canon = parse_html(res.text, other).canonical if res.status == 200 and res.text else None
                r.slash_variant = {"url": other, "status": res.status, "canonical": canon or "", "page": sample.url,
                                   "location": res.headers.get("location", "")}

    def _probe_soft_404(self) -> None:
        """Pide una URL que no existe: un sitio sano responde 404. Con 200 hay 'soft 404' (o un sitio que genera páginas)."""
        if self.result.platform in JS_RENDERED_PLATFORMS:
            return                       # las apps de una sola página responden 200 a todo: no es un hallazgo útil
        url = f"{self.scope.origin}/seo-auditor-prueba-{secrets.token_hex(6)}"
        res = self.fetcher.get(url)
        if res.status:
            self.result.soft404 = {"url": url, "status": res.status, "html": bool(res.text and "html" in
                                   (res.headers.get("content-type", "") or "").lower())}

    def _probe_search_referrer(self) -> None:
        """Visitas que llegan desde un buscador: ¿se las redirige a otro sitio? (hack de redirección condicional).

        Solo en sitios propios o autorizados. Se manda un Referer de buscador con un user-agent de navegador;
        NO se falsifica Googlebot. Sin seguir redirecciones: se mira a dónde apunta la respuesta.
        """
        sample = [p for p in self.result.pages.values() if p.indexable][:REFERRER_SAMPLE]
        for rec in sample:
            normal = self.fetcher.get(rec.url, read_body=False, headers={"User-Agent": BROWSER_UA})
            from_search = self.fetcher.get(rec.url, read_body=False, headers={
                "User-Agent": BROWSER_UA, "Referer": "https://www.google.com/"})
            loc = from_search.headers.get("location", "") if 300 <= from_search.status < 400 else ""
            base = normal.headers.get("location", "") if 300 <= normal.status < 400 else ""
            if loc and loc != base:
                self.result.referrer_probe.append({"url": rec.url, "status": from_search.status,
                                                   "location": resolve(rec.url, loc) or loc})
        self.result.notes.append(f"redirección por origen: se probaron {len(sample)} páginas con visita desde buscador")

    # ---------- cloaking: usuario frente a Googlebot (solo own/client) ----------
    def _compare_user_agents(self) -> None:
        """Pide una muestra de páginas con un UA de navegador y con el de Googlebot y compara el texto.

        Solo en sitios propios o autorizados (config.py lo exige). Un 403 al UA de Googlebot NO es cloaking:
        muchos sitios bloquean Googlebots falsos (verifican por IP), así que solo se comparan 200 con HTML.
        """
        from .parser import parse_html as _parse
        from .risk import CLOAK_MIN_WORDS, jaccard

        sample = [p for p in self.result.pages.values() if p.indexable][:CLOAK_SAMPLE]
        compared = 0
        for rec in sample:
            user = self.fetcher.get(rec.url, headers={"User-Agent": BROWSER_UA})
            bot = self.fetcher.get(rec.url, headers={"User-Agent": GOOGLEBOT_UA})
            if user.status != 200 or bot.status != 200 or not user.text or not bot.text:
                continue
            pu, pb = _parse(user.text, rec.url), _parse(bot.text, rec.url)
            if len(pu.main_words) < CLOAK_MIN_WORDS and len(pb.main_words) < CLOAK_MIN_WORDS:
                continue
            compared += 1
            rec.cloak = {"similarity": jaccard(frozenset(pu.main_words), frozenset(pb.main_words)),
                         "words": max(len(pu.main_words), len(pb.main_words)),
                         "title_user": pu.title or "", "title_bot": pb.title or ""}
        self.result.notes.append(f"cloaking: se compararon {compared} de {len(sample)} páginas (usuario frente a Googlebot)")

    # ---------- enlaces externos (solo own/client) ----------
    def _check_externals(self) -> None:
        r = self.result
        externals: list[str] = []
        for rec in r.pages.values():
            for link in rec.links:
                if not self.scope.same_host(link) and link not in externals:
                    externals.append(link)
        if len(externals) > MAX_EXTERNAL_CHECKS:
            r.notes.append(f"{len(externals)} enlaces externos; se verificaron los primeros {MAX_EXTERNAL_CHECKS}")
            externals = externals[:MAX_EXTERNAL_CHECKS]
        for link in externals:
            host = urlsplit(link).hostname or ""
            if not is_public_host(host):
                r.external[link] = 0  # no resuelve o apunta a una red privada: no se consulta
                continue
            res = self.fetcher.get(link, read_body=False)
            r.external[link] = res.status


def cert_days_left(host: str, port: int = 443, timeout: float = 6.0) -> int | None:
    """Días hasta el vencimiento del certificado HTTPS (negativo = vencido). None si no se pudo medir."""
    import socket
    import ssl
    import time
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((host, port), timeout=timeout) as raw:
            with ctx.wrap_socket(raw, server_hostname=host) as tls:
                exp = ssl.cert_time_to_seconds(tls.getpeercert()["notAfter"])
        return int((exp - time.time()) // 86400)
    except ssl.SSLCertVerificationError:
        return -1       # el certificado no valida (vencido, autofirmado o de otro dominio)
    except Exception:  # noqa: BLE001 - dato opcional
        return None
