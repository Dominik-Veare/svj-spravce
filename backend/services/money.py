"""Peněžní pomocné funkce: zaokrouhlení na haléře a rozúčtování metodou největšího zbytku.

Částky se v DB ukládají jako REAL, ale vždy zaokrouhlené na 2 desetinná místa
(viz validátory v models.py a migrace 6). Výpočty, kde by se mohly ztrácet haléře
(rozúčtování nákladu mezi byty), pracují v celých haléřích.
"""
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, Hashable, Iterable, Tuple


def round2(value) -> float:
    """Obchodní zaokrouhlení na haléře (0.005 -> 0.01), odolné vůči chybám binární reprezentace."""
    if value is None:
        return 0.0
    d = Decimal(repr(float(value))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return float(d)


def to_cents(value) -> int:
    return int(Decimal(repr(float(value or 0.0))).scaleb(2).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def allocate_largest_remainder(amount: float, weights: Iterable[Tuple[Hashable, float]]) -> Dict[Hashable, float]:
    """Rozdělí `amount` mezi klíče podle vah tak, aby součet podílů PŘESNĚ odpovídal částce.

    Metoda největšího zbytku (Hamilton) v celých haléřích:
    1. každý podíl = floor(haléře * váha / součet vah),
    2. zbývající haléře se přidělí podílům s největším zlomkovým zbytkem
       (při shodě rozhoduje pořadí klíčů – deterministicky).
    Záporná částka (dobropis, vratka) se rozdělí stejně a znaménko se vrátí.
    Pokud jsou všechny váhy nulové, rozdělí se rovným dílem.
    """
    items = [(k, max(0.0, float(w or 0.0))) for k, w in weights]
    if not items:
        return {}
    total_cents = to_cents(amount)
    sign = -1 if total_cents < 0 else 1
    cents = abs(total_cents)
    total_w = sum(w for _, w in items)
    if total_w <= 0:
        items = [(k, 1.0) for k, _ in items]
        total_w = float(len(items))

    # Váhy převedeme na Decimal, aby floor nebyl ovlivněn chybou float násobení
    dw = [(k, Decimal(repr(w))) for k, w in items]
    dtotal = sum(w for _, w in dw)
    base = {}
    remainders = []
    for idx, (k, w) in enumerate(dw):
        exact = Decimal(cents) * w / dtotal
        floor_part = int(exact)  # exact >= 0
        base[k] = floor_part
        remainders.append((exact - floor_part, -idx, k))
    left = cents - sum(base.values())
    remainders.sort(reverse=True)
    for i in range(left):
        base[remainders[i][2]] += 1
    return {k: sign * v / 100.0 for k, v in base.items()}
