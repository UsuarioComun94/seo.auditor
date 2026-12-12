"""Search Console (fase 4): solo para sitios propios o de clientes que den acceso. API gratuita.

Requisito: agregar el mail del service account como usuario (permiso "Restringido") de la propiedad en
Search Console. Sin ese permiso la API responde 403 y el motor sigue sin estos datos.
La propiedad puede ser de dominio ("sc-domain:ejemplo.com") o de prefijo de URL ("https://ejemplo.com/").
"""

from __future__ import annotations

from datetime import date, timedelta

DAYS = 28
LAG_DAYS = 3                      # Search Console tarda ~2-3 días en consolidar
PAGE_ROW_LIMIT = 5000
QUERY_ROW_LIMIT = 1000
PAIR_ROW_LIMIT = 5000


class GscError(RuntimeError):
    pass


def _query(svc, prop: str, dimension: str, start: str, end: str, limit: int) -> list[dict]:
    body = {"startDate": start, "endDate": end, "dimensions": [dimension], "rowLimit": limit, "dataState": "final"}
    try:
        resp = svc.searchanalytics().query(siteUrl=prop, body=body).execute()
    except Exception as exc:  # noqa: BLE001
        status = getattr(getattr(exc, "resp", None), "status", "")
        raise GscError(f"Search Console falló ({type(exc).__name__} {status})".strip()) from None
    return [{"key": r["keys"][0], "clicks": r.get("clicks", 0), "impressions": r.get("impressions", 0),
             "ctr": r.get("ctr", 0.0), "position": r.get("position", 0.0)} for r in resp.get("rows", [])]


def _pairs(svc, prop: str, start: str, end: str, limit: int = PAIR_ROW_LIMIT) -> list[dict]:
    """Consulta + página: qué página recibe cada búsqueda. Si falla, se sigue sin ese dato (no es crítico)."""
    body = {"startDate": start, "endDate": end, "dimensions": ["query", "page"], "rowLimit": limit, "dataState": "final"}
    try:
        resp = svc.searchanalytics().query(siteUrl=prop, body=body).execute()
    except Exception:  # noqa: BLE001
        return []
    return [{"query": r["keys"][0], "page": r["keys"][1], "clicks": r.get("clicks", 0),
             "impressions": r.get("impressions", 0), "position": r.get("position", 0.0)}
            for r in resp.get("rows", []) if len(r.get("keys", [])) == 2]


def _optional(svc, prop: str, dimension: str, start: str, end: str, limit: int) -> list[dict]:
    """Datos de contexto (evolución, dispositivos, países): si fallan se sigue sin ellos, no son críticos."""
    try:
        return _query(svc, prop, dimension, start, end, limit)
    except GscError:
        return []


def fetch(svc, prop: str, today: date | None = None) -> dict:
    today = today or date.today()
    end = today - timedelta(days=LAG_DAYS)
    start = end - timedelta(days=DAYS - 1)
    s, e = start.isoformat(), end.isoformat()
    ps, pe = (start - timedelta(days=DAYS)).isoformat(), (start - timedelta(days=1)).isoformat()
    hist_start = (end - timedelta(days=HISTORY_DAYS - 1)).isoformat()
    return {"property": prop, "start": s, "end": e,
            "pages": _query(svc, prop, "page", s, e, PAGE_ROW_LIMIT),
            "queries": _query(svc, prop, "query", s, e, QUERY_ROW_LIMIT),
            "pairs": _pairs(svc, prop, s, e),
            # Evolución diaria: se pide el período anterior también (56 días) para comparar contra él.
            "dates": _optional(svc, prop, "date", (start - timedelta(days=DAYS)).isoformat(), e, 2 * DAYS),
            "devices": _optional(svc, prop, "device", s, e, 10),
            "countries": _optional(svc, prop, "country", s, e, 15),
            # Tablero (v0.6): historia larga, series mensuales y período anterior para los Δ. Todo opcional.
            "history": _optional(svc, prop, "date", hist_start, e, HISTORY_DAYS + 5),
            "device_month": _monthly(svc, prop, ["date", "device"], hist_start, e),
            "country_month": _monthly(svc, prop, ["date", "country"], hist_start, e),
            "queries_prev": _optional(svc, prop, "query", ps, pe, QUERY_ROW_LIMIT),
            "pages_prev": _optional(svc, prop, "page", ps, pe, PAGE_ROW_LIMIT),
            "countries_prev": _optional(svc, prop, "country", ps, pe, 15),
            "ranges": _ranges(svc, prop, end, hist_start)}


HISTORY_DAYS = 480                # ~16 meses: lo máximo que conserva Search Console


def _monthly(svc, prop: str, dims: list[str], start: str, end: str, limit: int = 25000) -> list[dict]:
    """Serie mensual por una segunda dimensión (dispositivo, país). Se pide por día y se suma acá."""
    body = {"startDate": start, "endDate": end, "dimensions": dims, "rowLimit": limit, "dataState": "final"}
    try:
        resp = svc.searchanalytics().query(siteUrl=prop, body=body).execute()
    except Exception:  # noqa: BLE001
        return []
    agg: dict[str, list[float]] = {}
    for r in resp.get("rows", []):
        k = r.get("keys", [])
        if len(k) != 2 or len(k[0]) < 7:
            continue
        a = agg.setdefault(f"{k[0][:7]}|{k[1]}", [0.0, 0.0, 0.0])
        c, i = r.get("clicks", 0), r.get("impressions", 0)
        a[0] += c
        a[1] += i
        a[2] += r.get("position", 0.0) * i
    return [{"key": key, "clicks": int(v[0]), "impressions": int(v[1]),
             "ctr": (v[0] / v[1]) if v[1] else 0.0, "position": (v[2] / v[1]) if v[1] else 0.0}
            for key, v in sorted(agg.items())]


# Ventanas extra para el tablero: (días, tipo). El de 28 días actual y anterior ya se piden arriba.
RANGE_SPECS = [(7, "cur"), (7, "prev"), (7, "yoy"), (28, "yoy"), (90, "cur"), (90, "prev"), (90, "yoy")]
RANGE_LIMITS = {"queries": 500, "pages": 1000, "countries": 15}


def _ranges(svc, prop: str, end: date, hist_start: str) -> list[dict]:
    """Consultas, páginas y países de otras ventanas (7 y 90 días; anterior y mismo período del año pasado)."""
    out = []
    for w, kind in RANGE_SPECS:
        shift = {"cur": 0, "prev": w, "yoy": 364}[kind]
        e = end - timedelta(days=shift)
        st = e - timedelta(days=w - 1)
        if st.isoformat() < hist_start:
            continue
        item = {"w": w, "kind": kind, "start": st.isoformat(), "end": e.isoformat()}
        for name, dim in (("queries", "query"), ("pages", "page"), ("countries", "country")):
            item[name] = _optional(svc, prop, dim, item["start"], item["end"], RANGE_LIMITS[name])
        out.append(item)
    return out


def expected_ctr(position: float) -> float:
    """CTR orgánico típico por posición (aproximado; sirve como umbral, no como promesa)."""
    return 0.08 if position <= 3 else 0.03 if position <= 6 else 0.015 if position <= 10 else 0.0
