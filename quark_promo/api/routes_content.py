"""内容明细与重投。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from .. import repo
from ..models import RepublishIn

router = APIRouter(prefix="/api", tags=["content"])


def _with_url(draft: dict) -> dict:
    path = str(draft.get("image_path") or "").replace("\\", "/")
    draft["image_path"] = path
    draft["image_url"] = f"/media/cards/{path.rsplit('/', 1)[-1]}" if path else ""
    return draft


@router.get("/drafts")
def list_drafts(
    range: str = Query("day"),
    anchor: str | None = Query(None),
    platform: str = Query(""),
    status: str = Query(""),
    q: str = Query(""),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
) -> dict:
    data = repo.list_drafts(range, anchor, platform=platform, status=status, q=q, page=page, size=size)
    data["items"] = [_with_url(item) for item in data["items"]]
    return data


@router.get("/drafts/{draft_id}")
def get_draft(draft_id: int) -> dict:
    draft = repo.get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="稿件不存在")
    return _with_url(draft)


@router.post("/drafts/{draft_id}/republish")
def republish_draft(draft_id: int, body: RepublishIn, request: Request) -> dict:
    draft = repo.get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="稿件不存在")
    from ..runner import republish

    results = republish(draft_id, body.channels, request.app.state.settings)
    ok = all(item["status"] != "failed" for item in results)
    return {"ok": ok, "results": results}
