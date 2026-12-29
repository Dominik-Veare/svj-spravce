"""Roční vyúčtování služeb (výpočet v services/settlement.py)."""
from typing import Optional

from fastapi import APIRouter, Depends

from database import db_dep
from services.settlement import calculate_settlement as _calculate_settlement

router = APIRouter(prefix="/api", tags=["Vyúčtování"])


@router.get("/settlement/{year}")
def calculate_settlement(year: int, delivery_date: Optional[str] = None, conn=Depends(db_dep)):
    """`delivery_date` (volitelně, RRRR-MM-DD) = datum doručení vyúčtování vlastníkům;
    lhůta pro vrácení přeplatku / úhradu nedoplatku = +4 měsíce (bez něj od 30. 4. následujícího roku)."""
    return _calculate_settlement(conn, year, delivery_date=delivery_date)
