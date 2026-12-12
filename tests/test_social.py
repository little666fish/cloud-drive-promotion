"""本机发布接口与浏览器编辑器测试。拦截全部站外请求，不连接真实账号。"""

import sys
import socket
import threading
import time
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
import uvicorn

from quark_promo import db, repo
from quark_promo.app import create_app
from quark_promo.config import Settings
from quark_promo.api import routes_social as api
from quark_promo.publishers import social


def payload(platform):
    return {"resource_id": 1, "platform": platform, "forum": "测试" if platform == "tieba" else "",
            "title": "编辑器测试标题", "body": "测试正文\n第二行 ABC 123"}


class SocialApiTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(db, "DB_PATH", Path(tmp.name) / "test.db"))
        db.init_db()
        repo.create_resource({"title": "资源", "share_url": "https://pan.quark.cn/s/example", "active": 1})
        app = FastAPI()
        app.include_router(api.router)
        self.session = app.state.social = api.SocialSession()
        self.addCleanup(self.session.close)
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1:8899",
                                                 client=("127.0.0.1", 9999),
                                                 headers={"X-Promo-Action": "social"}))
        self.page = self.enterContext(patch.object(self.session, "_page")).return_value
        self.page.is_closed.return_value = False
        self.prepare = self.enterContext(patch.object(social, "prepare"))
        self.submit = self.enterContext(patch.object(social, "submit", return_value=("published", "发布成功")))

    def post(self, route, data, **kwargs):
        return self.client.post(f"/api/social/{route}", json=data, **kwargs)

    def test_local_only_and_validation(self):
        data = payload("tieba")
        for headers in ({"origin": "https://example.org"}, {"x-promo-action": ""}, {"host": "example.org"}):
            self.assertEqual(self.post("prepare", data, headers=headers).status_code, 403)
        for changed in ({"forum": ""}, {"title": "短"}, {"platform": "other"}, {"url": "https://example.org"},
                        {"platform": "xiaohongshu", "title": "A" * 21}):
            self.assertEqual(self.post("prepare", dict(data, **changed)).status_code, 422)
        self.prepare.assert_not_called()

    def test_only_explicit_one_time_confirmation_can_submit(self):
        result = self.post("prepare", payload("tieba")).json()
        self.assertEqual(result["status"], "prepared")
        request = {"token": result["token"], "action": "publish"}
        self.assertEqual(self.post("finish", request).status_code, 422)
        self.submit.assert_not_called()
        request["confirm_public"] = True
        self.assertEqual(self.post("finish", request).json()["status"], "published")
        self.assertEqual(self.post("finish", request).status_code, 409)
        self.submit.assert_called_once()
        rows = self.client.get("/api/social/history/1").json()["items"]
        self.assertEqual([r["status"] for r in rows], ["published", "prepared"])

    def test_changed_resource_cannot_send(self):
        token = self.post("prepare", payload("zhihu")).json()["token"]
        repo.update_resource(1, {"active": 0})
        self.assertEqual(self.post("finish", {"token": token, "action": "save"}).status_code, 409)
        self.submit.assert_not_called()

    def test_card_does_not_restore_removed_share_info(self):
        with patch.object(api, "render_card", return_value=True) as render:
            data = self.post("prepare", payload("xiaohongshu")).json()
        self.assertEqual(data["status"], "prepared")
        self.assertEqual(render.call_args.kwargs["share_url"], "")
        self.assertEqual(render.call_args.kwargs["share_code"], "")

    def test_timeout_does_not_retry_or_report_success(self):
        self.submit.side_effect = social.Error("secret detail")
        token = self.post("prepare", payload("zhihu")).json()["token"]
        request = {"token": token, "action": "publish", "confirm_public": True}
        result = self.post("finish", request).json()
        self.assertEqual(result["status"], "unknown")
        self.assertNotIn("secret", result["message"])
        self.assertEqual(self.post("finish", request).status_code, 409)
        self.submit.assert_called_once()


PAGES = {
    "tieba": """<button>发贴</button><div id="tb-editor-title" contenteditable="true"></div>
        <div id="tb-editor-content" contenteditable="true"></div>""",
    "xiaohongshu": """<div>上传图文</div><button>上传图片</button>
        <input type="file" accept="image/png"><input placeholder="填写标题">
        <div class="tiptap" contenteditable="true"
             onkeydown="if(event.key==='Enter' && event.shiftKey) event.preventDefault()"></div>
        <button onclick="receipt.textContent='已保存到草稿箱'">暂存离开</button>""",
    "zhihu": """<textarea placeholder="请输入标题"></textarea>
        <div class="public-DraftEditor-content" contenteditable="true"></div><span>已自动保存</span>""",
}


class SocialEditorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = driver.chromium.launch(headless=True, channel="msedge" if sys.platform == "win32" else None)
        cls.addClassCleanup(cls.browser.close)

    def editor(self, platform):
        context = self.browser.new_context()
        self.addCleanup(context.close)
        page = context.new_page()
        html = ('<meta charset="utf-8">' + PAGES[platform] +
                """<button onclick="receipt.textContent='发布成功'">发布</button><span id="receipt"></span>""")
        page.route("**/*", lambda route: route.fulfill(content_type="text/html", body=html))
        post = payload(platform)
        with tempfile.TemporaryDirectory() as tmp:
            card = Path(tmp) / "card.png"
            card.write_bytes(b"test")
            social.prepare(page, post, card)
        return page, post

    def test_editors_and_receipts(self):
        for platform in PAGES:
            with self.subTest(platform=platform):
                page, post = self.editor(platform)
                self.assertEqual(page.locator("#receipt").inner_text(), "")
                if platform == "xiaohongshu":
                    self.assertEqual(page.locator("input[type=file]").evaluate("el=>el.files.length"), 1)
                action = "publish" if platform == "tieba" else "save"
                expected = "published" if action == "publish" else "saved"
                self.assertEqual(social.submit(page, post, action)[0], expected)

    def test_edited_content_is_not_submitted(self):
        page, post = self.editor("tieba")
        page.locator("#tb-editor-title").fill("改了标题")
        with self.assertRaises(social.EditorError):
            social.submit(page, post, "publish")
        self.assertEqual(page.locator("#receipt").inner_text(), "")

    def test_zhihu_reopens_numbered_draft_and_compares_body(self):
        page, post = self.editor("zhihu")
        page.evaluate("history.replaceState(null, '', '/p/12345/edit')")
        html = ('<meta charset="utf-8"><textarea placeholder="标题">' + post["title"] +
                '</textarea><div contenteditable="true" class="public-DraftEditor-content">' +
                post["body"].replace("\n", "<br>") + '</div>')
        page.context.route("**/*", lambda r: r.fulfill(content_type="text/html", body=html))
        self.assertEqual(social.submit(page, post, "save")[0], "saved")
        html = html.replace("ABC", "XYZ")
        self.assertEqual(social.submit(page, post, "save")[0], "unknown")
        self.assertEqual(page.context.pages, [page])

    def test_xhs_local_draft_must_be_unique_recent_and_have_cover(self):
        page, post = self.editor("xiaohongshu")
        page.get_by_text("暂存离开").evaluate("e=>e.remove()")
        started = time.time() - 30
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        item = f"""<div class="draft-item"><span class="draft-title-text">{post["title"]}</span>
            <span class="draft-time">保存于{stamp}</span>
            <img src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=="></div>"""
        page.context.route("**/*", lambda r: r.fulfill(content_type="text/html", body=html))
        for entries, status in [(item, "saved"), (item * 2, "unknown"),
                                (item.replace(stamp, "2020-01-01 00:00:00"), "unknown"),
                                (item.replace("R0lGODlh", "AAAAAAAA"), "unknown")]:
            html = ('<meta charset="utf-8"><span class="draft-title">草稿箱</span>'
                    '<span>图文笔记(1)</span>' + entries)
            self.assertEqual(social.submit(page, post, "save", started=started)[0], status)
            self.assertEqual(page.context.pages, [page])
        self.assertEqual(page.locator("#receipt").inner_text(), "")

    def test_different_forum_and_stale_success_do_not_submit(self):
        page, post = self.editor("tieba")
        with self.assertRaises(social.EditorError):
            social.submit(page, dict(post, forum="别的吧"), "publish")
        page.locator("#receipt").evaluate("el => el.textContent='发布成功'")
        with self.assertRaises(social.EditorError):
            social.submit(page, post, "publish")

    def test_login_and_existing_content_stop_before_writing(self):
        for text in ("请先登录", "已有标题"):
            with self.subTest(text=text):
                page = self.browser.new_page()
                self.addCleanup(page.close)
                html = '<meta charset="utf-8">' + PAGES["tieba"].replace('contenteditable="true"></div>',
                                                                        f'contenteditable="true">{text}</div>', 1)
                page.route("**/*", lambda route: route.fulfill(content_type="text/html", body=html))
                with self.assertRaises(social.EditorError):
                    social.prepare(page, payload("tieba"), None)
                self.assertEqual(page.locator("#tb-editor-title").inner_text(), text)

    def test_tieba_login_guide_blocks_editor(self):
        page, post = self.editor("tieba")
        page.locator("body").evaluate("""el=>el.insertAdjacentHTML(
            'afterbegin','<span class="login-guide-highlight">登录</span>')""")
        with self.assertRaisesRegex(social.EditorError, "重新登录"):
            social.submit(page, post, "publish")
        self.assertEqual(page.locator("#receipt").inner_text(), "")

    def test_dashboard_to_editor_and_back(self):
        """从实际面板点到后端和另一个浏览器，两个浏览器均不能访问真实平台。"""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.enterContext(patch.object(db, "DB_PATH", base / "db.sqlite"))
        self.enterContext(patch.object(api, "DATA_DIR", base))

        def isolated_context(driver):
            context = driver.chromium.launch_persistent_context(
                str(base / "profile"), headless=True, channel="msedge" if sys.platform == "win32" else None,
            )
            html = ('<meta charset="utf-8">' + PAGES["xiaohongshu"] +
                    '<button>发布</button><span id="receipt"></span>')
            context.route("**/*", lambda route: route.fulfill(content_type="text/html", body=html))
            return context

        self.enterContext(patch.object(api, "launch", side_effect=isolated_context))
        app = create_app(Settings({"schedule": {"enabled": False}}))
        repo.create_resource({"title": "独立测试资源", "share_url": "https://pan.quark.cn/s/example",
                              "share_code": "1234", "active": 1})
        sock = self.enterContext(socket.socket())
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", ws="none"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 10)
        self.addCleanup(setattr, server, "should_exit", True)
        deadline = time.monotonic() + 10
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(server.started)
        page = self.browser.new_page(viewport={"width": 1030, "height": 760})
        self.addCleanup(page.close)
        page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url + "/") else route.abort())
        page.set_default_timeout(12000)
        page.goto(url + "/#/resources")
        page.locator('[data-action="social-resource"]').click()
        modal = page.locator("#social-modal")
        self.assertTrue(modal.locator('[name="prepare"]').is_disabled())
        modal.locator("select").select_option("xiaohongshu")
        self.assertTrue(modal.locator('[name="publish"]').is_hidden())
        modal.locator('[name="prepare"]').click()
        modal.locator('[name="save"]').wait_for()
        self.assertEqual(modal.locator("#social-status").get_attribute("data-status"), "prepared")
        page.once("dialog", lambda dialog: dialog.dismiss())
        modal.locator('[name="publish"]').click()
        modal.locator('[name="save"]').click()
        modal.locator('#social-status[data-status="saved"]').wait_for()
        self.assertTrue(modal.locator('[name="publish"]').is_hidden())
        with db.session() as conn:
            self.assertEqual([r[0] for r in conn.execute("SELECT status FROM social_posts ORDER BY id")],
                             ["prepared", "saved"])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM publishes").fetchone()[0], 0)
