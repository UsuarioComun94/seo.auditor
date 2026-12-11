"""Bing Webmaster Tools (gratis): consultas por las que Bing muestra tu sitio.

- Autenticación: clave de API del usuario (Bing Webmaster → Configuración → Acceso a la API). Un solo permiso: leer.
  La clave identifica a la persona, no al sitio: sirve para todos sus sitios verificados en Bing.
- Endpoint JSON documentado por Microsoft: https://ssl.bing.com/webmaster/api.svc/json/<Método>?apikey=...
  Métodos usados: GetUserSites (probar la clave) y GetQueryStats (consultas del sitio).
- Bing actualiza estos datos por semana y no entrega CTR: se calcula clics/impresiones.
- La clave nunca se imprime: los errores no incluyen la URL del pedido (la lleva en la query string).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

import requests

BASE_URL = "https://ssl.bing.com/webmaster/api.svc/json"
DAYS = 28
MAX_QUERIES = 1000
_DATE_RE = re.compile(r"/Date\((-?\d+)")


class BingError(RuntimeError):
    pass


def _parse_date(raw) -> date | None:
    """Bing devuelve '/Date(1316156400000-0700)/' (milisegundos desde 1970)."""
    m = _DATE_RE.search(str(raw or ""))
    if not m:
        return None
    try:
        return datetime.fromtimestamp(int(m.group(1)) / 1000, tz=timezone.utc).date()
    except (OverflowError, OSError, ValueError):
        return None


class BingClient:
    def __init__(self, api_key: str, session: requests.Session | None = None, timeout: float = 30.0, base_url: str | None = None):
        self.key, self.session, self.timeout, self.base_url = api_key.strip(), session or requests.Session(), timeout, base_url or BASE_URL

    def _get(self, method: str, **params) -> list[dict]:
        if not self.key:
            raise BingError("No hay clave de Bing.")
        try:
            resp = self.session.get(f"{self.base_url}/{method}", params={**params, "apikey": self.key}, timeout=self.timeout)
        except requests.RequestException as exc:
            raise BingError(f"Bing no respondió ({type(exc).__name__})") from None   # sin URL: llevaría la clave
        if resp.status_code != 200:
            detail = ""
            try:
                body = resp.json()
                detail = str(body.get("Message") or "")[:80]
            except ValueError:
                pass
            hint = " (la clave no es válida)" if detail == "InvalidApiKey" else ""
            raise BingError(f"Bing respondió {resp.status_code}{': ' + detail if detail else ''}{hint}")
        try:
            data = resp.json().get("d", [])
        except (ValueError, AttributeError):
            raise BingError("Bing devolvió una respuesta que no se pudo leer") from None
        return data if isinstance(data, list) else []

    def sites(self) -> list[dict]:
        """[{url, verificado}] de las propiedades del usuario."""
        return [{"url": s.get("Url", ""), "verificado": bool(s.get("IsVerified"))} for s in self._get("GetUserSites")]

    def query_stats(self, site_url: str) -> list[dict]:
        return self._get("GetQueryStats", siteUrl=site_url)


def _site_candidates(domain: str) -> list[str]:
    """Bing exige la URL tal como se verificó (con o sin barra final, http o https, con o sin www)."""
    host = re.sub(r"^https?://", "", domain.strip()).split("/")[0].lower()
    bare = host[4:] if host.startswith("www.") else host
    out = []
    for h in (host, bare, "www." + bare):
        for u in (f"https://{h}/", f"https://{h}", f"http://{h}/"):
            if u not in out:
                out.append(u)
    return out


def match_site(sites: list[dict], domain: str) -> str:
    """La propiedad verificada de Bing que corresponde al dominio, o ''."""
    wanted = {u.rstrip("/").lower() for u in _site_candidates(domain)}
    for s in sites:
        if s.get("verificado") and s.get("url", "").rstrip("/").lower() in wanted:
            return s["url"]
    return ""


def fetch(client: BingClient, domain: str, today: date | None = None) -> dict:
    """{'site','start','end','queries':[{key,clicks,impressions,ctr,position}]} de los últimos 28 días."""
    site = match_site(client.sites(), domain)
    if not site:
        raise BingError("Ese sitio no está verificado en tu cuenta de Bing Webmaster Tools")
    today = today or date.today()
    start = today - timedelta(days=DAYS)
    agg: dict[str, dict] = {}
    for r in client.query_stats(site):
        try:                                   # una fila rara no debe tirar abajo todos los datos de Bing
            d = _parse_date(r.get("Date"))
            q = str(r.get("Query") or "").strip()
            if not q or d is None or d < start or d > today:
                continue
            imp = int(float(r.get("Impressions") or 0))
            clicks = int(float(r.get("Clicks") or 0))
            pos = float(r.get("AvgImpressionPosition") or 0)
        except (AttributeError, TypeError, ValueError):
            continue
        slot = agg.setdefault(q, {"clicks": 0, "impressions": 0, "pos_weight": 0.0})
        slot["clicks"] += clicks
        slot["impressions"] += imp
        slot["pos_weight"] += pos * imp
    rows = []
    for q, s in agg.items():
        imp = s["impressions"]
        rows.append({"key": q, "clicks": s["clicks"], "impressions": imp,
                     "ctr": round(s["clicks"] / imp, 4) if imp else 0.0,
                     "position": round(s["pos_weight"] / imp, 1) if imp else 0.0})
    rows.sort(key=lambda r: -r["impressions"])
    return {"site": site, "start": start.isoformat(), "end": today.isoformat(), "queries": rows[:MAX_QUERIES]}
