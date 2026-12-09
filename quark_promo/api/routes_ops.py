"""运行控制、调度设置、渠道清单。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from .. import repo
from ..models import SettingsIn

router = APIRouter(prefix="/api", tags=["ops"])


@router.get("/settings")
def get_settings(request: Request) -> dict:
    state = request.app.state
    return {"settings": state.settings.masked(), "scheduler": state.scheduler.info()}


@router.put("/settings")
def put_settings(body: SettingsIn, request: Request) -> dict:
    state = request.app.state
    if not isinstance(body.payload, dict) or not body.payload:
        raise HTTPException(status_code=400, detail="配置不能为空")
    state.settings.replace(body.payload)
    state.scheduler.reschedule()
    return {"ok": True, "scheduler": state.scheduler.info()}


@router.post("/run-now")
def run_now(request: Request) -> dict:
    state = request.app.state
    from ..runner import launch

    run_id, already = launch(state.settings, "manual")
    return {"ok": True, "run_id": run_id, "already_running": already}


@router.get("/runs")
def list_runs(limit: int = Query(20, ge=1, le=200)) -> dict:
    return {"items": repo.list_runs(limit)}


@router.get("/runs/{run_id}")
def get_run(run_id: int) -> dict:
    run = repo.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="运行记录不存在")
    return {"run": run, "events": repo.list_events(run_id)}


@router.get("/channels")
def list_channels(request: Request) -> dict:
    from ..publishers.registry import channel_infos

    return {"items": channel_infos(request.app.state.settings)}
