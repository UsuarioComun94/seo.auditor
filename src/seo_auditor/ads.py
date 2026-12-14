"""Pauta (solo lectura): métricas de Meta Ads y ChatGPT Ads para cruzarlas con SEO y con la web.

- Credenciales: Meta usa un token (de usuario del sistema, que no vence, o de larga duración) con permiso `ads_read`;
  ChatGPT Ads usa una clave de API de anunciante. Ambas se guardan solo en la carpeta local del usuario (o en secretos de
  GitHub) y NUNCA se imprimen ni se devuelven a la interfaz: los errores no incluyen URL ni cabeceras.
- Todo es de lectura: no se crea, edita ni pausa nada en las cuentas publicitarias.
- Estado de verificación (2026-12-13): la forma del pedido de ChatGPT Ads sale de la documentación oficial; el formato exacto de
  la respuesta y la ruta para listar cuentas NO figuran en la página que se pudo leer, así que el lector es tolerante y
  hay que confirmarlo con una cuenta real. Meta: versión de Graph API v26.0 según la documentación; los parámetros de insights
  son los habituales de la API, no pudieron releerse hoy en la página oficial.
"""

from __future__ import annotations

import json
from datetime import date, timedelta

import requests

DAYS = 28
META_BASE = "https://graph.facebook.com/v26.0"
CHATGPT_BASE = "https://api.ads.openai.com"
MAX_PAGES = 10
TIKTOK_BASE = "https://business-api.tiktok.com"
GOOGLE_ADS_BASE = "https://googleads.googleapis.com"
GOOGLE_ADS_VERSION = "v26"
ADS_SCOPE = "https://www.googleapis.com/auth/adwords"
PLATFORM_LABEL = {"meta": "Pauta: Meta", "chatgpt": "Pauta: ChatGPT", "tiktok": "Pauta: TikTok", "google": "Pauta: Google"}

# Acciones de Meta que se cuentan como resultado, en orden de preferencia: si hay compras, el resultado son compras.
META_RESULT_TYPES = (
    ("compras", ("omni_purchase", "purchase", "offsite_conversion.fb_pixel_purchase")),
    ("clientes potenciales", ("lead", "onsite_conversion.lead_grouped", "offsite_conversion.fb_pixel_lead")),
    ("conversaciones de mensajería", ("onsite_conversion.messaging_conversation_started_7d",)),
)


class AdsError(RuntimeError):
    pass


def _num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _blank(**kw) -> dict:
    d = {"id": "", "name": "", "impressions": 0.0, "clicks": 0.0, "spend": 0.0, "conversions": 0.0, "value": 0.0,
         "reach": 0.0, "frequency": 0.0, "conv_type": ""}
    d.update(kw)
    return d


class _Http:
    def __init__(self, session: requests.Session | None, timeout: float):
        self.session, self.timeout = session or requests.Session(), timeout

    def get_json(self, url: str, headers: dict, params: dict | list | None, who: str, body: dict | None = None) -> dict:
        try:
            if body is not None:
                resp = self.session.post(url, headers=headers, json=body, timeout=self.timeout)
            else:
                resp = self.session.get(url, headers=headers, params=params, timeout=self.timeout)
        except requests.RequestException as exc:
            raise AdsError(f"{who} no respondió ({type(exc).__name__})") from None      # sin URL ni cabeceras
        if resp.status_code != 200:
            detail = ""
            try:
                body = resp.json()
                err = body.get("error", body)
                detail = str(err.get("message") if isinstance(err, dict) else err)[:100]
            except ValueError:
                pass
            hint = {401: " (la credencial no es válida o venció)", 403: " (la credencial no tiene permiso sobre esa cuenta)",
                    429: " (límite de pedidos: probá más tarde)"}.get(resp.status_code, "")
            raise AdsError(f"{who} respondió {resp.status_code}{hint}{': ' + detail if detail and resp.status_code not in (401, 403) else ''}")
        try:
            data = resp.json()
        except ValueError:
            raise AdsError(f"{who} devolvió una respuesta que no es JSON") from None
        return data if isinstance(data, dict) else {"data": data}


# ------------------------------------------------------------------ Meta
class MetaAdsClient:
    def __init__(self, token: str, session: requests.Session | None = None, timeout: float = 30.0, base_url: str | None = None):
        self.token, self.http, self.base = token.strip(), _Http(session, timeout), (base_url or META_BASE).rstrip("/")

    def _headers(self) -> dict:
        if not self.token:
            raise AdsError("No hay token de Meta.")
        return {"Authorization": f"Bearer {self.token}"}

    def accounts(self) -> list[dict]:
        data = self.http.get_json(f"{self.base}/me/adaccounts", self._headers(),
                                  {"fields": "account_id,name,currency,account_status", "limit": 100}, "Meta")
        return [{"id": str(a.get("account_id") or a.get("id", "")).replace("act_", ""), "name": a.get("name", ""),
                 "currency": a.get("currency", ""), "active": a.get("account_status") == 1} for a in data.get("data", [])]

    def insights(self, account: str, since: str, until: str, level: str = "campaign", daily: bool = False) -> list[dict]:
        acct = "act_" + str(account).replace("act_", "").strip()
        params = {"level": level, "time_range": json.dumps({"since": since, "until": until}), "limit": 500,
                  "fields": "campaign_id,campaign_name,account_currency,impressions,reach,frequency,clicks,inline_link_clicks,spend,actions,action_values"}
        if daily:
            params["time_increment"] = 1
        rows: list[dict] = []
        url = f"{self.base}/{acct}/insights"
        for _ in range(MAX_PAGES):
            data = self.http.get_json(url, self._headers(), params, "Meta")
            rows += [r for r in data.get("data", []) if isinstance(r, dict)]
            nxt = (data.get("paging") or {}).get("next")
            if not nxt:
                break
            url, params = nxt, None
        return [self._row(r) for r in rows]

    @staticmethod
    def _row(r: dict) -> dict:
        acts = {a.get("action_type"): _num(a.get("value")) for a in r.get("actions", []) or []}
        vals = {a.get("action_type"): _num(a.get("value")) for a in r.get("action_values", []) or []}
        conv, ctype, value = 0.0, "", 0.0
        for label, types in META_RESULT_TYPES:
            found = [t for t in types if t in acts]
            if found:
                conv, ctype = acts[found[0]], label
                value = vals.get(found[0], 0.0) if label == "compras" else 0.0
                break
        out = _blank(id=str(r.get("campaign_id", "")), name=r.get("campaign_name", "") or "Cuenta", impressions=_num(r.get("impressions")),
                     clicks=_num(r.get("inline_link_clicks") or r.get("clicks")), spend=_num(r.get("spend")), conversions=conv,
                     value=value, reach=_num(r.get("reach")), frequency=_num(r.get("frequency")), conv_type=ctype)
        out["currency"] = r.get("account_currency", "")
        out["date"] = r.get("date_start", "")
        return out


# ------------------------------------------------------------------ ChatGPT Ads
class ChatGptAdsClient:
    FIELDS = ("campaign_id", "campaign_name", "impressions", "clicks", "spend", "ctr", "conversions", "order_created_attributed_sales")

    def __init__(self, key: str, session: requests.Session | None = None, timeout: float = 30.0, base_url: str | None = None):
        self.key, self.http, self.base = key.strip(), _Http(session, timeout), (base_url or CHATGPT_BASE).rstrip("/")

    def _headers(self) -> dict:
        if not self.key:
            raise AdsError("No hay clave de ChatGPT Ads.")
        return {"Authorization": f"Bearer {self.key}"}

    def insights(self, since: str, until: str, level: str = "campaign", tz: str = "UTC") -> list[dict]:
        params = [("aggregation_level", level), ("time_granularity", "none"),
                  ("time_ranges[]", json.dumps({"type": "date_range", "since": since, "until": until, "timezone": tz}))]
        params += [("fields[]", f) for f in self.FIELDS]
        data = self.http.get_json(f"{self.base}/v1/ad_account/insights", self._headers(), params, "ChatGPT Ads")
        rows = data.get("data", data.get("rows", []))
        cur = data.get("account_currency", "")
        out = []
        for r in rows if isinstance(rows, list) else []:
            if not isinstance(r, dict):
                continue
            row = _blank(id=str(r.get("campaign_id", "")), name=r.get("campaign_name", "") or "Cuenta", impressions=_num(r.get("impressions")),
                         clicks=_num(r.get("clicks")), spend=_num(r.get("spend")), conversions=_num(r.get("conversions")),
                         value=_num(r.get("order_created_attributed_sales")), conv_type="conversiones")
            row["currency"] = r.get("account_currency", cur)
            out.append(row)
        return out


# ------------------------------------------------------------------ TikTok Ads
class TikTokAdsClient:
    """Reportes integrados de TikTok. Sin verificar contra la documentación oficial (no se pudo abrir hoy): la forma de la
    respuesta (data.list[].dimensions / metrics) y el header Access-Token salen de la API conocida; confirmarlo con una cuenta real."""

    METRICS = ("campaign_name", "spend", "impressions", "clicks", "conversion", "currency")

    def __init__(self, token: str, session: requests.Session | None = None, timeout: float = 30.0, base_url: str | None = None):
        self.token, self.http, self.base = token.strip(), _Http(session, timeout), (base_url or TIKTOK_BASE).rstrip("/")

    def _headers(self) -> dict:
        if not self.token:
            raise AdsError("No hay token de TikTok.")
        return {"Access-Token": self.token}

    def _check(self, data: dict) -> dict:
        code = data.get("code", 0)
        if code not in (0, "0", None):
            raise AdsError(f"TikTok respondió con error {code}: {str(data.get('message', ''))[:100]}")
        return data

    def advertisers_ping(self, advertiser: str) -> None:
        self.insights(advertiser, "2000-01-01", "2000-01-01", page_size=1)

    def insights(self, advertiser: str, since: str, until: str, page_size: int = 1000) -> list[dict]:
        out = []
        for page in range(1, MAX_PAGES + 1):
            params = {"advertiser_id": advertiser, "report_type": "BASIC", "data_level": "AUCTION_CAMPAIGN",
                      "dimensions": json.dumps(["campaign_id"]), "metrics": json.dumps(list(self.METRICS)),
                      "start_date": since, "end_date": until, "page": page, "page_size": page_size}
            data = self._check(self.http.get_json(f"{self.base}/open_api/v1.3/report/integrated/get/", self._headers(), params, "TikTok"))
            body = data.get("data") or {}
            for r in body.get("list", []) or []:
                dim, met = r.get("dimensions") or {}, r.get("metrics") or {}
                row = _blank(id=str(dim.get("campaign_id", "")), name=met.get("campaign_name", "") or "Cuenta", impressions=_num(met.get("impressions")),
                             clicks=_num(met.get("clicks")), spend=_num(met.get("spend")), conversions=_num(met.get("conversion")),
                             conv_type="conversiones")
                row["currency"] = met.get("currency", "")
                out.append(row)
            info = body.get("page_info") or {}
            if page >= int(info.get("total_page", 1) or 1):
                break
        return out


# ------------------------------------------------------------------ Google Ads
class GoogleAdsClient:
    """Google Ads por REST. `access` es un objeto con .access_token() (se renueva solo). Sin verificar contra una cuenta real: la
    documentación oficial leída hoy se contradice sobre el developer token (dice que se retiró el 9/9/2026 y a la vez lo lista como
    cabecera), así que se envía solo si el usuario lo cargó."""

    GAQL = ("SELECT customer.currency_code, campaign.id, campaign.name, metrics.impressions, metrics.clicks, metrics.cost_micros, metrics.conversions, "
            "metrics.conversions_value, metrics.search_budget_lost_impression_share, metrics.search_rank_lost_impression_share "
            "FROM campaign WHERE segments.date BETWEEN '{a}' AND '{b}' AND campaign.status != 'REMOVED'")

    def __init__(self, access, developer_token: str = "", login_customer_id: str = "", session: requests.Session | None = None,
                 timeout: float = 30.0, base_url: str | None = None, version: str = GOOGLE_ADS_VERSION):
        self.access, self.dev, self.login = access, developer_token.strip(), login_customer_id.replace("-", "").strip()
        self.http, self.base, self.v = _Http(session, timeout), (base_url or GOOGLE_ADS_BASE).rstrip("/"), version

    def _headers(self) -> dict:
        try:
            tok = self.access.access_token()
        except Exception as exc:  # noqa: BLE001 - OAuthError: el mensaje ya es legible y no lleva secretos
            raise AdsError(str(exc) or "Google Ads no está conectado") from None
        h = {"Authorization": f"Bearer {tok}"}
        if self.dev:
            h["developer-token"] = self.dev
        if self.login:
            h["login-customer-id"] = self.login
        return h

    def accessible(self) -> list[str]:
        data = self.http.get_json(f"{self.base}/{self.v}/customers:listAccessibleCustomers", self._headers(), None, "Google Ads")
        return [str(n).split("/")[-1] for n in data.get("resourceNames", [])]

    def insights(self, customer: str, since: str, until: str) -> list[dict]:
        cid = str(customer).replace("-", "").strip()
        rows, token = [], None
        for _ in range(MAX_PAGES):
            body = {"query": self.GAQL.format(a=since, b=until), "pageSize": 1000}
            if token:
                body["pageToken"] = token
            data = self.http.get_json(f"{self.base}/{self.v}/customers/{cid}/googleAds:search", self._headers(), None, "Google Ads", body=body)
            for r in data.get("results", []) or []:
                c, m = r.get("campaign") or {}, r.get("metrics") or {}
                row = _blank(id=str(c.get("id", "")), name=c.get("name", "") or "Cuenta", impressions=_num(m.get("impressions")),
                             clicks=_num(m.get("clicks")), spend=_num(m.get("costMicros")) / 1_000_000, conversions=_num(m.get("conversions")),
                             value=_num(m.get("conversionsValue")), conv_type="conversiones")
                row["currency"] = (r.get("customer") or {}).get("currencyCode", "")
                row["is_lost_budget"] = _num(m.get("searchBudgetLostImpressionShare"))
                row["is_lost_rank"] = _num(m.get("searchRankLostImpressionShare"))
                rows.append(row)
            token = data.get("nextPageToken")
            if not token:
                break
        return rows


class OAuthAccess:
    """Token de acceso de Google a partir del refresh token guardado (mismo mecanismo que Search Console)."""

    def __init__(self, store, session=None):
        from .gsc_oauth import RestGscService
        self._svc = RestGscService(store, session=session) if session else RestGscService(store)

    def access_token(self) -> str:
        return self._svc._access()


class EnvStore:
    """Credenciales OAuth desde variables de entorno (GitHub Actions): mismo contorno que TokenStore.load()."""

    def __init__(self, prefix: str = "GOOGLE_ADS_"):
        import os
        self._d = {"client_id": os.environ.get(prefix + "CLIENT_ID", ""), "client_secret": os.environ.get(prefix + "CLIENT_SECRET", ""),
                   "refresh_token": os.environ.get(prefix + "REFRESH_TOKEN", "")}

    def load(self):
        return self._d if self._d["client_id"] and self._d["refresh_token"] else None


# ------------------------------------------------------------------ resumen para el motor
def _sum(rows: list[dict]) -> dict:
    t = {k: sum(r.get(k, 0.0) for r in rows) for k in ("impressions", "clicks", "spend", "conversions", "value")}
    t["ctr"] = t["clicks"] / t["impressions"] if t["impressions"] else 0.0
    t["cpc"] = t["spend"] / t["clicks"] if t["clicks"] else 0.0
    t["cpa"] = t["spend"] / t["conversions"] if t["conversions"] else 0.0
    t["cvr"] = t["conversions"] / t["clicks"] if t["clicks"] else 0.0
    t["roas"] = t["value"] / t["spend"] if t["spend"] and t["value"] else 0.0
    w = [(r.get("frequency", 0.0), r.get("impressions", 0.0)) for r in rows]
    tot = sum(i for _, i in w)
    t["frequency"] = sum(f * i for f, i in w) / tot if tot else 0.0
    for k in ("is_lost_budget", "is_lost_rank"):
        t[k] = sum(r.get(k, 0.0) * r.get("impressions", 0.0) for r in rows) / tot if tot else 0.0
    return t


def summarize(rows: list[dict]) -> dict:
    return _sum(rows)


def windows(today: date | None = None, days: int = DAYS) -> tuple[tuple[str, str], tuple[str, str]]:
    """(actual, anterior). Los anuncios consolidan en horas: el período termina ayer."""
    end = (today or date.today()) - timedelta(days=1)
    start = end - timedelta(days=days - 1)
    pe = start - timedelta(days=1)
    ps = pe - timedelta(days=days - 1)
    return (start.isoformat(), end.isoformat()), (ps.isoformat(), pe.isoformat())


def fetch_meta(client: MetaAdsClient, account: str, today: date | None = None) -> dict:
    (cs, ce), (ps, pe) = windows(today)
    cur, prev = client.insights(account, cs, ce), client.insights(account, ps, pe)
    daily = client.insights(account, ps, ce, level="account", daily=True)
    cur_ccy = next((r.get("currency") for r in cur + prev if r.get("currency")), "")
    return {"platform": "meta", "account": str(account), "currency": cur_ccy, "start": cs, "end": ce, "prev_start": ps, "prev_end": pe,
            "cur": cur, "prev": prev, "daily": daily}


def fetch_chatgpt(client: ChatGptAdsClient, today: date | None = None) -> dict:
    (cs, ce), (ps, pe) = windows(today)
    cur, prev = client.insights(cs, ce), client.insights(ps, pe)
    ccy = next((r.get("currency") for r in cur + prev if r.get("currency")), "")
    return {"platform": "chatgpt", "account": "", "currency": ccy, "start": cs, "end": ce, "prev_start": ps, "prev_end": pe,
            "cur": cur, "prev": prev, "daily": []}


def fetch_tiktok(client: TikTokAdsClient, advertiser: str, today: date | None = None) -> dict:
    (cs, ce), (ps, pe) = windows(today)
    cur, prev = client.insights(advertiser, cs, ce), client.insights(advertiser, ps, pe)
    ccy = next((r.get("currency") for r in cur + prev if r.get("currency")), "")
    return {"platform": "tiktok", "account": str(advertiser), "currency": ccy, "start": cs, "end": ce, "prev_start": ps, "prev_end": pe,
            "cur": cur, "prev": prev, "daily": []}


def fetch_google(client: GoogleAdsClient, customer: str, today: date | None = None) -> dict:
    (cs, ce), (ps, pe) = windows(today)
    cur, prev = client.insights(customer, cs, ce), client.insights(customer, ps, pe)
    return {"platform": "google", "account": str(customer), "currency": next((r.get("currency") for r in cur + prev if r.get("currency")), ""), "start": cs, "end": ce, "prev_start": ps, "prev_end": pe,
            "cur": cur, "prev": prev, "daily": []}
