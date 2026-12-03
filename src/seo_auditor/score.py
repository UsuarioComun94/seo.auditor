"""Puntaje de salud SEO (0-100), versión 2 (provisoria: calibrada con 3 sitios reales, falta ampliar).

    por regla  = peso de su gravedad * (PISO + (1 - PISO) * alcance)
    alcance    = incidencias de la regla / URLs rastreadas, tope 1
    castigo    = suma de lo anterior sobre las reglas white hat que se dispararon
    puntaje    = 100 * exp(-castigo / score_scale)

Por qué no una suma lineal por página (versión 1): un problema repetido en cada página (por ejemplo, el título de
la versión en inglés copiado del español) se contaba decenas de veces y un sitio sin problemas altos ni críticos
quedaba en 15 sobre 100. Ahora cada regla cuesta como máximo su peso: pesa que exista (PISO) y qué parte del sitio
alcanza. Las señales de riesgo (grey/black hat) no entran: se reportan aparte.
"""

from __future__ import annotations

import math

from .models import Issue

DEFAULT_SCALE = 10.0
FLOOR = 0.2          # fracción del peso que cuesta una regla aunque afecte a una sola página
SCORE_VERSION = 2


def compute_score(issues: list[Issue], urls_crawled: int, weights: dict[str, int | float],
                  scale: float = DEFAULT_SCALE) -> float:
    per_rule: dict[str, list] = {}
    for i in issues:
        if i.hat == "white":
            slot = per_rule.setdefault(i.rule_id, [0, 0.0])
            slot[0] += 1
            slot[1] = max(slot[1], weights.get(i.severity, 0))
    total = max(urls_crawled, 1)
    penalty = sum(w * (FLOOR + (1 - FLOOR) * min(1.0, n / total)) for n, w in per_rule.values())
    return round(100.0 * math.exp(-penalty / scale), 1)


ALL_MODES = {"own", "client", "competitor"}


def comparable_rule_ids(rules: dict) -> set[str]:
    """Reglas que corren en TODOS los modos: la base para comparar sitios propios con ajenos.

    Rendimiento queda afuera: depende de APIs externas y de cuota, y puede faltar en algunos sitios."""
    return {r.id for r in rules.values() if set(r.modes) >= ALL_MODES and r.category != "performance"}


def compute_comparable_score(issues: list[Issue], urls_crawled: int, weights: dict, rules: dict,
                             scale: float = DEFAULT_SCALE) -> float:
    ids = comparable_rule_ids(rules)
    return compute_score([i for i in issues if i.rule_id in ids], urls_crawled, weights, scale)
