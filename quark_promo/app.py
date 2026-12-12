"""FastAPI 应用组装：面板、接口、静态资源、调度器。"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from . import repo
from .api import routes_content, routes_ops, routes_quark, routes_resources, routes_social, routes_stats
from .config import CARD_DIR, PUBLIC_DIR, WEB_DIR, Settings, ensure_dirs
from .db import init_db
from .scheduler import PipelineScheduler

log = logging.getLogger("quark_promo")


def create_app(settings: Settings | None = None) -> FastAPI:
    ensure_dirs()
    settings = settings or Settings.load()
    init_db(settings=settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        log.info("面板启动：http://%s:%s", host, port)
        app.state.scheduler.start()
        try:
            yield
        finally:
            app.state.scheduler.shutdown()
            app.state.social.close()

    host = settings.get("server", "host", default="127.0.0.1")
    port = settings.get("server", "port", default=8899)

    app = FastAPI(title="夸克网盘 AI 推广中枢", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.version = __version__

    def _tick() -> None:
        from .runner import launch

        run_id, reused = launch(app.state.settings, "schedule")
        log.info("定时触发：run_id=%s reused=%s", run_id, reused)

    app.state.scheduler = PipelineScheduler(settings, _tick)
    app.state.social = routes_social.SocialSession()

    app.include_router(routes_stats.router)
    app.include_router(routes_content.router)
    app.include_router(routes_resources.router)
    app.include_router(routes_ops.router)
    app.include_router(routes_quark.router)
    app.include_router(routes_social.router)

    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")
    app.mount("/public", StaticFiles(directory=str(PUBLIC_DIR), html=True), name="public")
    app.mount("/media/cards", StaticFiles(directory=str(CARD_DIR)), name="cards")

    @app.get("/", include_in_schema=False)
    def index():
        page = WEB_DIR / "index.html"
        if not page.exists():
            return HTMLResponse("<h1>面板文件缺失</h1><p>请检查 quark_promo/web/index.html</p>", status_code=500)
        return FileResponse(page, media_type="text/html; charset=utf-8")

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        return HTMLResponse(status_code=204)

    return app
