"""Qué empeoró (o mejoró) desde la corrida anterior, a partir del libro de un sitio."""

from __future__ import annotations

SCORE_DROP = 3.0          # puntos de caída que ya merecen aviso


def _rows(book: dict, tab: str) -> list[dict]:
    t = (book.get("tabs") or {}).get(tab) or {}
    cols = t.get("columns", [])
    return [dict(zip(cols, list(r) + [""] * (len(cols) - len(r)))) for r in t.get("rows", [])]


def _num(v):
    try:
        return float(str(v).replace(",", "."))
    except ValueError:
        return None


def compare(book: dict) -> dict:
    """Devuelve {nivel, mensajes, ...}. nivel: primera | atencion | mejor | igual."""
    hist = _rows(book, "Historico")
    issues = _rows(book, "Issues")
    if not hist:
        return {"nivel": "sin_datos", "mensajes": [], "puntaje": None, "delta": None}
    cur = _num(hist[-1].get("puntaje"))
    prev = _num(hist[-2].get("puntaje")) if len(hist) > 1 else None
    delta = None if cur is None or prev is None else round(cur - prev, 1)
    new = [i for i in issues if i.get("estado") == "nuevo"]
    resolved = [i for i in issues if i.get("estado") == "resuelto"]
    new_crit = [i for i in new if i.get("severidad") == "critical"]
    new_high = [i for i in new if i.get("severidad") == "high"]
    msgs: list[str] = []
    atk = [r for r in _rows(book, "Riesgo") if str(r.get("regla_id", "")).startswith("ATK")
           and r.get("nivel_riesgo") in ("critical", "high")]
    if atk:
        rules = ", ".join(sorted({r["regla_id"] for r in atk}))
        msgs.append(f"Posible compromiso del sitio: {len(atk)} señal(es) ({rules}). Mirá Señales de riesgo y actuá cuanto antes.")
    if prev is None:
        return {"nivel": "atencion" if atk else "primera",
                "mensajes": msgs + ["Primera corrida: todavía no hay con qué comparar."],
                "puntaje": cur, "delta": None, "nuevos": len(new), "resueltos": 0, "compromiso": len(atk)}
    attention = bool(atk)
    if delta is not None and delta <= -SCORE_DROP:
        msgs.append(f"El puntaje bajó {abs(delta):.1f} puntos ({prev:g} → {cur:g}).")
        attention = True
    if new_crit:
        msgs.append(f"{len(new_crit)} problema(s) crítico(s) nuevo(s).")
        attention = True
    if new_high:
        msgs.append(f"{len(new_high)} problema(s) alto(s) nuevo(s).")
        attention = True
    if resolved:
        msgs.append(f"Se resolvieron {len(resolved)} problema(s).")
    if delta is not None and delta >= SCORE_DROP:
        msgs.append(f"El puntaje subió {delta:.1f} puntos ({prev:g} → {cur:g}).")
    level = "atencion" if attention else "mejor" if (delta or 0) >= SCORE_DROP or (resolved and not new) else "igual"
    if not msgs:
        msgs.append("Sin cambios importantes desde la corrida anterior.")
    return {"nivel": level, "mensajes": msgs, "puntaje": cur, "delta": delta, "nuevos": len(new),
            "resueltos": len(resolved), "nuevos_criticos": len(new_crit), "nuevos_altos": len(new_high),
            "compromiso": len(atk)}


def explain_notes(notes: list[str]) -> list[tuple[str, str]]:
    """Traduce las notas técnicas del rastreo a avisos que se entienden. nivel: importante | info."""
    out: list[tuple[str, str]] = []
    text = "\n".join(notes)
    if "render_js pedido pero no disponible" in text:
        reason = ""
        for line in text.splitlines():
            if "render_js pedido pero no disponible:" in line:
                reason = line.split("no disponible:", 1)[1].split("; se usa", 1)[0].strip()[:200]
        out.append(("importante", "Este sitio necesita JavaScript y no se pudo abrir ningún navegador (Chromium, Edge ni Chrome), "
                    "así que se leyó solo el HTML sin ejecutar. Los hallazgos de esta corrida (títulos, H1, descripciones, "
                    "enlaces) pueden ser falsos. Andá a Ajustes → «Sitios con JavaScript» → «Probar navegador» para ver el "
                    "motivo exacto" + (f" (motivo registrado: {reason})" if reason else "") + " y volvé a auditar."))
    if "no se rastreó ninguna página" in text:
        out.append(("importante", "No se pudo rastrear ninguna página (el sitio no respondió o robots.txt lo bloquea): el "
                    "puntaje y los hallazgos de esta corrida no son confiables y no se marcó nada como resuelto."))
    if "robots.txt bloquea todo el sitio" in text:
        out.append(("importante", "robots.txt bloquea todo el sitio a todos los buscadores. Se rastreó igual por ser un sitio propio, "
                    "pero Google no puede rastrearlo: si no fue intencional, corregilo cuanto antes."))
    if "sin clave de API" in text or "cuota agotada" in text:
        out.append(("info", "No se midió la velocidad: falta la clave de PageSpeed (Ajustes → Velocidad)."))
    if "sitemap no disponible" in text:
        out.append(("info", "El sitio no tiene un sitemap accesible; se rastreó siguiendo los enlaces."))
    if "robots.txt no disponible" in text:
        out.append(("info", "No se pudo leer robots.txt; se asumió que todo el sitio se puede rastrear."))
    return out
