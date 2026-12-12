"""本机面板的交互发布，和定时采集、重新投放相互独立。"""

from __future__ import annotations

import secrets
import threading
import time
from contextlib import suppress
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .. import db, repo
from ..config import DATA_DIR
from ..pipeline.card import render_card
from ..social_browser import SITES, launch

Platform = Literal["tieba", "xiaohongshu", "zhihu"]


def _local(request: Request):
    if (request.url.hostname not in {"127.0.0.1", "localhost", "::1"}
            or not request.client or request.client.host not in {"127.0.0.1", "::1"}
            or request.headers.get("x-promo-action") != "social"
            or request.headers.get("origin", str(request.base_url).rstrip("/")) != str(request.base_url).rstrip("/")):
        raise HTTPException(403, "请从本机推广面板操作")


router = APIRouter(prefix="/api/social", tags=["social"], dependencies=[Depends(_local)])


class Post(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    resource_id: int = Field(gt=0)
    draft_id: int | None = Field(default=None, gt=0)
    platform: Platform
    forum: str = Field(default="", max_length=50)
    title: str = Field(min_length=1, max_length=100, pattern=r"^[^\r\n]+$")
    body: str = Field(min_length=1, max_length=20000)


class Finish(BaseModel):
    token: str = Field(min_length=20, max_length=100)
    action: Literal["save", "publish"]
    confirm_public: bool = False


def _resource(post: Post) -> dict:
    row = repo.get_resource(post.resource_id)
    if not row or not row["active"]:
        raise HTTPException(409, "资源不存在或已停用")
    if post.draft_id:
        draft = repo.get_draft(post.draft_id)
        if not draft or draft["resource_id"] != post.resource_id or draft["platform"] != post.platform:
            raise HTTPException(409, "稿件、平台与关联资源不匹配")
    if post.platform == "tieba" and (not post.forum or not 5 <= len(post.title) <= 31):
        raise HTTPException(422, "请填写目标吧名，标题需为 5 至 31 字")
    if post.platform == "xiaohongshu" and len(post.title) > 20:
        raise HTTPException(422, "请将小红书标题精简至 20 字以内")
    return row


def _record(post: Post, status: str, message: str) -> dict:
    with db.session() as conn:
        conn.execute(
            "INSERT INTO social_posts(resource_id,draft_id,platform,forum,status,message,created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (post.resource_id, post.draft_id, post.platform, post.forum, status, message, db.now_iso()),
        )
    if status == "published" and post.draft_id:
        repo.add_publish({"draft_id": post.draft_id, "channel": post.platform, "platform": post.platform,
                          "target": post.forum or message, "status": "success"})
    return {"status": status, "message": message}


class SocialSession:
    """Playwright 同步对象固定在一个线程，每个确认码只能对应一张编辑页。"""

    def __init__(self):
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="social")
        self.lock = threading.Lock()
        self.driver = self.context = None
        self.pending = {}

    def run(self, fn, *args):
        if not self.lock.acquire(blocking=False):
            raise HTTPException(409, "正在处理其他发布操作，请稍后重试")
        try:
            return self.pool.submit(fn, *args).result()
        finally:
            self.lock.release()

    def _stop(self):
        self.pending.clear()
        if self.driver:
            try:
                if self.context:
                    with suppress(Exception):
                        self.context.close()
            finally:
                self.driver.stop()
                self.driver = self.context = None

    def close(self):
        try:
            if self.driver:
                self.pool.submit(self._stop).result()
        finally:
            self.pool.shutdown()

    def _page(self):
        try:
            from playwright.sync_api import Error, sync_playwright
        except ImportError:
            raise HTTPException(503, "请安装 requirements.txt 中的 playwright")
        if self.context:
            try:
                return self.context.new_page()
            except Error:
                self._stop()
        try:
            self.driver = sync_playwright().start()
            self.context = launch(self.driver)
            if self.context.pages and self.context.pages[0].url == "about:blank":
                return self.context.pages[0]
            return self.context.new_page()
        except Error:
            self._stop()
            raise HTTPException(503, "无法启动发布浏览器，请关闭单独启动的登录窗口并检查 Edge 安装")

    def login(self, platform):
        page = self._page()
        try:
            page.goto(SITES[platform], wait_until="commit", timeout=20000)
            page.bring_to_front()
        except Exception:
            raise HTTPException(502, "无法打开平台，请检查网络和专用浏览器")
        return {"message": "已打开专用浏览器。请在该窗口登录，完成后回到面板预填。"}

    def prepare(self, post: Post):
        resource = _resource(post)
        page = self._page()
        from ..publishers import social

        self.pending = {k: v for k, v in self.pending.items() if time.monotonic() < v[0] and not v[1].is_closed()}
        token = secrets.token_urlsafe(32)
        card = None
        try:
            if post.platform == "xiaohongshu":
                card = DATA_DIR / "social-cards" / f"{secrets.token_hex(12)}.png"
                url, code = resource["share_url"], resource["share_code"]
                include_share = url in post.body and (not code or f"提取码：{code}" in post.body)
                lines = [line.strip() for line in post.body.splitlines()
                         if line.strip() and line.strip() != post.title and url not in line
                         and not line.strip().startswith("提取码")]
                if not render_card(card, title=post.title, subtitle="", platform=post.platform,
                                   lines=lines[:4], share_url=url if include_share else "",
                                   share_code=code if include_share else ""):
                    raise social.EditorError("生成小红书封面失败")
            started = time.time()
            social.prepare(page, post.model_dump(), card)
        except social.EditorError as exc:
            return _record(post, "failed", str(exc))
        except social.Error:
            return _record(post, "failed", "编辑器加载或填写失败，请检查专用浏览器里的登录与页面提示")
        finally:
            if card:
                card.unlink(missing_ok=True)
        self.pending[token] = (time.monotonic() + 900, page, post, resource, started)
        return {**_record(post, "prepared", "标题与正文已核对，请检查专用窗口，尚未发布"), "token": token}

    def finish(self, body: Finish):
        if body.action == "publish" and not body.confirm_public:
            raise HTTPException(422, "公开发布需要明确确认")
        item = self.pending.pop(body.token, None)
        if not item or time.monotonic() >= item[0]:
            raise HTTPException(409, "预填已过期或已提交，请先核对平台记录")
        _, page, post, resource, started = item
        if _resource(post) != resource:
            raise HTTPException(409, "资源已变更，请重新核对内容")
        from ..publishers import social
        try:
            status, message = social.submit(page, post.model_dump(), body.action, started=started)
        except social.EditorError as exc:
            status, message = "failed", str(exc)
        except social.Error:
            status, message = "unknown", "平台交互中断，请到平台核实，勿重复发送"
        return _record(post, status, message)


@router.post("/login/{platform}")
def login(platform: Platform, request: Request):
    service = request.app.state.social
    return service.run(service.login, platform)


@router.post("/prepare")
def prepare(post: Post, request: Request):
    service = request.app.state.social
    return service.run(service.prepare, post)


@router.post("/finish")
def finish(body: Finish, request: Request):
    service = request.app.state.social
    return service.run(service.finish, body)


@router.get("/history/{resource_id}")
def history(resource_id: int):
    with db.session() as conn:
        rows = conn.execute("SELECT platform,forum,status,message,created_at FROM social_posts "
                            "WHERE resource_id=? ORDER BY id DESC LIMIT 10", (resource_id,))
        return {"items": [dict(row) for row in rows]}
