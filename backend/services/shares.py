"""Podíly bytů na společných částech domu.

Podíl z prohlášení vlastníka (apartments.ownership_share, např. '653/10000' nebo '6,53 %') se použije,
jen když ho mají vyplněný všechny byty – jinak by se míchal s plochou. Do té doby platí podíl podle
podlahové plochy. Stejné váhy používá vyúčtování, shromáždění i evidence bytů."""
import re
from fractions import Fraction
from typing import Dict, Optional, Tuple


def parse_share(text) -> Optional[Fraction]:
    """'653/10000' nebo '6,53 %' → zlomek z celku, prázdné → None, jinak ValueError."""
    s = re.sub(r"\s", "", str(text or "")).replace(",", ".")
    if not s:
        return None
    m = re.fullmatch(r"(\d+(?:\.\d+)?)/(\d+(?:\.\d+)?)", s)
    if m and Fraction(m.group(2)) > 0:
        share = Fraction(m.group(1)) / Fraction(m.group(2))
    elif re.fullmatch(r"\d+(?:\.\d+)?%", s):
        share = Fraction(s[:-1]) / 100
    else:
        raise ValueError("Podíl zapište zlomkem (653/10000) nebo v procentech (6,53 %).")
    if not 0 < share <= 1:
        raise ValueError("Podíl musí být větší než 0 a nejvýše celek.")
    return share


def share_weights(apartments) -> Tuple[Dict[int, Fraction], str]:
    """({id bytu: váha}, 'declared' = podíly z prohlášení | 'area' = podlahová plocha)."""
    rows = [dict(a) for a in apartments]
    declared = {}
    for a in rows:
        try:
            share = parse_share(a.get("ownership_share"))
        except ValueError:
            share = None
        if share is None:
            break
        declared[a["id"]] = share
    if rows and len(declared) == len(rows):
        return declared, "declared"
    return {a["id"]: Fraction(str(a.get("area_sqm") or 0)) for a in rows}, "area"
