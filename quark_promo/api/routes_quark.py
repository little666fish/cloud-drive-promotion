"""夸克网盘连接：授权状态、目录浏览、生成分享链接并入库。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from .. import quarkdrive, repo

router = APIRouter(prefix="/api/quark", tags=["quark"])


@router.get("/status")
def quark_status(request: Request) -> dict:
    return quarkdrive.status(request.app.state.settings)


@router.post("/login")
def quark_login(request: Request) -> dict:
    try:
        return quarkdrive.login_start(request.app.state.settings)
    except quarkdrive.QuarkError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/files")
def quark_files(request: Request, fid: str = Query("0")) -> dict:
    try:
        return quarkdrive.browse(request.app.state.settings, fid)
    except quarkdrive.QuarkError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class LoginTokenIn(BaseModel):
    token: str = Field(min_length=4, max_length=2000)


@router.post("/login-token")
def quark_login_token(body: LoginTokenIn, request: Request) -> dict:
    try:
        return quarkdrive.login_with_token(request.app.state.settings, body.token)
    except quarkdrive.QuarkError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class ShareItem(BaseModel):
    fid: str = Field(min_length=1, max_length=120)
    name: str = Field(default="", max_length=200)


class ShareIn(BaseModel):
    items: list[ShareItem] = Field(min_length=1, max_length=20)
    url_type: int = Field(default=2, ge=1, le=2)
    expired_type: int = Field(default=1, ge=1, le=7)
    category: str = Field(default="", max_length=64)
    keywords: str = Field(default="", max_length=300)


@router.post("/share")
def quark_share(body: ShareIn, request: Request) -> dict:
    settings = request.app.state.settings
    created: list[dict] = []
    failed: list[dict] = []
    for item in body.items:
        title = (item.name or "夸克资源").strip()[:200]
        try:
            shared = quarkdrive.share(
                settings,
                item.fid,
                title,
                url_type=body.url_type,
                expired_type=body.expired_type,
            )
        except quarkdrive.QuarkError as exc:
            failed.append({"fid": item.fid, "name": title, "message": str(exc)})
            continue

        row = repo.create_resource(
            {
                "title": title,
                "keywords": body.keywords.strip() or quarkdrive.keywords_from_name(title),
                "share_url": shared["share_url"],
                "share_code": shared["share_code"],
                "category": body.category.strip() or str(settings.get("quark", "category", default="夸克网盘")),
                "note": "由夸克网盘目录自动生成",
                "active": 1,
            }
        )
        created.append(
            {
                "resource_id": row.get("id"),
                "title": title,
                "share_url": shared["share_url"],
                "share_code": shared["share_code"],
                "fid": item.fid,
            }
        )
    return {"ok": not failed, "created": created, "failed": failed}
