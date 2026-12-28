"""Renderizado de JavaScript con Chromium (Playwright), para sitios que arman el HTML en el navegador
(Google Sites, SPAs). Es opcional: sin Playwright instalado el crawl sigue con el HTML crudo.

Reglas de seguridad y cortesía:
- Mismo user-agent identificable del crawl (no se hace pasar por Chrome ni por Googlebot).
- Cada render cuenta como un pedido más y respeta la pausa configurada.
- Anti-SSRF: se abortan los pedidos del navegador a hosts que no son públicos (un script de la página no
  puede llevar al runner a redes internas). Imágenes, fuentes y media no se descargan.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from .fetcher import is_public_host

BLOCKED_TYPES = {"image", "media", "font"}


class RenderUnavailable(RuntimeError):
    pass


class Renderer:
    def __init__(self, user_agent: str, timeout_ms: int = 20000, allow_private: bool = False):
        self.user_agent = user_agent
        self.timeout_ms = timeout_ms
        self.settle_ms = 1500
        self.allow_private = allow_private      # solo para pruebas con servidores locales
        self._pw = self._browser = self._ctx = None
        self._host_cache: dict[str, bool] = {}
        self.blocked_requests = 0
        self.engine = ""

    @staticmethod
    def _launch(pw, detail: int = 80):
        """Chromium propio si está; si no, el Edge o Chrome ya instalados en la computadora (no se baja nada)."""
        errors = []
        for channel in (None, "msedge", "chrome"):
            try:
                return pw.chromium.launch(channel=channel) if channel else pw.chromium.launch(), channel or "chromium"
            except Exception as exc:  # noqa: BLE001
                why = (str(exc).strip().splitlines() or [type(exc).__name__])[0][:detail]
                errors.append(f"{channel or 'chromium'}: {why}")
        raise RuntimeError("; ".join(errors))

    def start(self) -> None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise RenderUnavailable("Playwright no está instalado") from exc
        try:
            self._pw = sync_playwright().start()
            self._browser, self.engine = self._launch(self._pw)
            self._ctx = self._browser.new_context(user_agent=self.user_agent, java_script_enabled=True)
            self._ctx.route("**/*", self._route)
        except Exception as exc:  # noqa: BLE001
            self.close()
            raise RenderUnavailable(f"no se pudo iniciar un navegador (Chromium, Edge ni Chrome): {exc}") from exc

    def probe(self, detail: int = 220) -> tuple[bool, str]:
        """Prueba real: abre el navegador y arma una página mínima. Devuelve (ok, motivo legible)."""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            return False, "Playwright no está instalado"
        pw = None
        try:
            pw = sync_playwright().start()
            browser, engine = self._launch(pw, detail)
            try:
                page = browser.new_page()
                page.set_content("<h1>ok</h1><script>document.title='js'</script>")
                ok = page.title() == "js"
            finally:
                browser.close()
            return ok, f"Funciona con {engine}." if ok else f"Abrió {engine} pero no ejecutó JavaScript."
        except Exception as exc:  # noqa: BLE001
            return False, f"No arrancó: {str(exc).strip()[:2 * detail]}" if str(exc).strip() else f"No arrancó ({type(exc).__name__})"
        finally:
            if pw:
                try:
                    pw.stop()
                except Exception:  # noqa: BLE001
                    pass

    def _host_ok(self, host: str) -> bool:
        if self.allow_private:
            return True
        if host not in self._host_cache:
            self._host_cache[host] = is_public_host(host)
        return self._host_cache[host]

    def _route(self, route) -> None:
        req = route.request
        parts = urlsplit(req.url)
        if req.resource_type in BLOCKED_TYPES or parts.scheme not in ("http", "https") \
                or not self._host_ok(parts.hostname or ""):
            if req.resource_type not in BLOCKED_TYPES:
                self.blocked_requests += 1
            route.abort()
        else:
            route.continue_()

    def render(self, url: str) -> str | None:
        """HTML del DOM luego de ejecutar JS, o None si falla (el crawl usa entonces el HTML crudo)."""
        if self._ctx is None:
            self.start()
        page = self._ctx.new_page()
        try:
            page.goto(url, wait_until="networkidle", timeout=self.timeout_ms)
            # Algunas plataformas (Google Sites) insertan marcos y bloques después de que la red se calma: se espera un poco
            # y se baja la página una vez para que carguen los bloques diferidos.
            page.wait_for_timeout(self.settle_ms)
            try:
                page.mouse.wheel(0, 2000)
                page.wait_for_timeout(400)
            except Exception:  # noqa: BLE001
                pass
            return page.content()
        except Exception:  # noqa: BLE001 - timeout o error de página: se degrada al HTML crudo
            return None
        finally:
            page.close()

    def close(self) -> None:
        for obj in (self._ctx, self._browser):
            try:
                if obj:
                    obj.close()
            except Exception:  # noqa: BLE001
                pass
        try:
            if self._pw:
                self._pw.stop()
        except Exception:  # noqa: BLE001
            pass
        self._pw = self._browser = self._ctx = None
