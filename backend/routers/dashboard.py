"""Hlavní přehled (výpočet v services/dashboard.py)."""
from fastapi import APIRouter, Depends

from database import db_dep
from services.dashboard import build_dashboard

router = APIRouter(prefix="/api", tags=["Dashboard"])


@router.get("/dashboard")
def get_dashboard(conn=Depends(db_dep)):
    return build_dashboard(conn)
