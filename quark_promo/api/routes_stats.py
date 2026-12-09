"""统计接口：概览、趋势、平台分布、健康检查。"""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from .. import repo
from ..config import DB_PATH
from ..models import RANGES

router = APIRouter(prefix="/api", tags=["stats"])


def _range(value: str) -> str:
    return value if value in RANGES else "day"


@router.get("/health")
def health(request: Request) -> dict:
    state = request.app.state
    info = state.scheduler.info()
    return {
        "ok": True,
        "version": state.version,
        "database": "ok" if DB_PATH.exists() else "missing",
        "scheduler": info,
    }


@router.get("/stats/overview")
def stats_overview(
    request: Request,
    range: str = Query("day"),
    anchor: str | None = Query(None),
) -> dict:
    data = repo.overview(_range(range), anchor)
    info = request.app.state.scheduler.info()
    data["schedule_enabled"] = info["enabled"]
    data["next_run"] = info["next_run"]
    return data


@router.get("/stats/trend")
def stats_trend(
    range: str = Query("day"),
    anchor: str | None = Query(None),
) -> dict:
    key = _range(range)
    return {"range": key, "anchor": anchor or "", "buckets": repo.trend(key, anchor)}


@router.get("/stats/platforms")
def stats_platforms(
    range: str = Query("day"),
    anchor: str | None = Query(None),
) -> dict:
    return {"items": repo.platform_stats(_range(range), anchor)}
