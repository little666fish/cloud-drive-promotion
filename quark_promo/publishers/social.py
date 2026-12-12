"""三个网页编辑器的公开操作。预填和最终提交必须分开调用。"""

from __future__ import annotations

import re
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import Error, Page

from ..social_browser import editor_url, on_site

FIELDS = {
    "tieba": (
        '#tb-editor-title[contenteditable]:not([contenteditable=false]), #tb-editor-title [contenteditable]:not([contenteditable=false]), '
        '#tb-editor-title input, input[placeholder*="贴子标题"]',
        '#tb-editor-content[contenteditable]:not([contenteditable=false]), #tb-editor-content [contenteditable]:not([contenteditable=false])',
    ),
    "zhihu": (
        'textarea[placeholder*="标题"], input[placeholder*="标题"], .WriteIndex-titleInput textarea',
        '.public-DraftEditor-content[contenteditable=true], .ProseMirror[contenteditable=true], '
        '.DraftEditor-root [contenteditable=true]',
    ),
    "xiaohongshu": (
        'input[placeholder*="标题"], textarea[placeholder*="标题"], .titleInput input',
        '.tiptap[contenteditable=true], .ProseMirror[contenteditable=true], .ql-editor[contenteditable=true]',
    ),
}
LOGIN = re.compile(r"^(短信登录|密码登录|验证码登录|登录/注册|扫码登录|请先登录|登录后发布|安全验证|请完成验证)$")
SAVED = re.compile(r"^(草稿已保存|已保存至草稿箱|保存草稿成功|已保存草稿|已保存|已自动保存|已存入草稿箱|已保存到草稿箱|已保存至草稿)( [\d:]+)?$")
SUCCESS = re.compile(r"^(发布成功|发表成功|发贴成功|发帖成功|发布笔记成功|笔记发布成功|文章发布成功)[！!。]?$")
REVIEW = re.compile(r"^(审核中|已提交审核|已发布，审核中|发布成功，审核中|正在审核)$")
ZH_EDIT = re.compile(r"^https://zhuanlan\.zhihu\.com/p/\d+/edit$")
UNKNOWN = ("unknown", "没有收到明确回执，请在平台检查作品或草稿箱，勿重复发送")


class EditorError(Exception):
    """只向面板传递安全的错误提示，不包含页面内容或 Playwright 日志。"""


def _checked(page: Page, platform: str, forum: str) -> None:
    if page.is_closed():
        raise EditorError("编辑页已关闭，请重新预填")
    if not on_site(page.url, platform) or page.get_by_text(LOGIN).filter(visible=True).count():
        raise EditorError("请在专用浏览器完成登录或验证，再重新预填")
    if platform == "tieba":
        if parse_qs(urlsplit(page.url).query).get("kw") != [forum]:
            raise EditorError("当前贴吧与所选吧名不一致，已停止")
        if page.locator(".login-guide-highlight, .pass-text-input-userName").filter(visible=True).count():
            raise EditorError("贴吧需要重新登录。请在面板打开专用浏览器登录百度，保持窗口打开，再预填")


def _fields(page: Page, platform: str):
    return tuple(page.locator(selector).filter(visible=True).first for selector in FIELDS[platform])


def _text(field) -> str:
    if field.evaluate("el => el.isContentEditable"):
        return field.inner_text().strip()
    return field.input_value().strip()


def _same(actual: str, expected: str) -> bool:
    # 富文本编辑器可能将一个换行渲染为两个段落间距。
    return re.sub(r"\n+", "\n", actual.replace("\r", "")) == re.sub(r"\n+", "\n", expected.replace("\r", ""))


def verify(page: Page, post: dict) -> None:
    _checked(page, post["platform"], post["forum"])
    title, body = _fields(page, post["platform"])
    if not _same(_text(title), post["title"]) or not _same(_text(body), post["body"]):
        raise EditorError("标题或正文与预览不一致，请检查截断、改动或编辑器提示，未提交")


def _write(field, value: str, *, paragraph: bool = False) -> None:
    if not field.evaluate("el => el.isContentEditable"):
        field.fill(value)
        return
    field.click()
    for index, line in enumerate(value.splitlines()):
        if index:
            # 小红书的 Tiptap 忽略软换行，必须新建段落。
            field.press("Enter" if paragraph else "Shift+Enter")
        if line:
            field.page.keyboard.insert_text(line)


def prepare(page: Page, post: dict, card: Path | None) -> None:
    platform, forum = post["platform"], post["forum"]
    page.set_default_timeout(8000)
    page.goto(editor_url(platform, forum), wait_until="domcontentloaded", timeout=30000)
    page.bring_to_front()
    _checked(page, platform, forum)
    try:
        if platform == "tieba":
            page.get_by_text(re.compile(r"^\+?\s*发[帖贴]$")).filter(visible=True).last.click()
        elif platform == "xiaohongshu":
            if not card or not card.is_file():
                raise EditorError("小红书需要一张封面图")
            tab = page.get_by_text("上传图文", exact=True).filter(visible=True).first
            tab.wait_for()
            if not page.get_by_text("上传图片", exact=True).first.is_visible():
                tab.click()
            upload = page.locator('input[type=file][accept*="image"],input[type=file][accept*=".jpg"],input[type=file][accept*=".png"]').first
            upload.wait_for(state="attached")
            _checked(page, platform, forum)
            upload.set_input_files(str(card))
        title, body = _fields(page, platform)
        title.wait_for(timeout=15000)
        body.wait_for()
    except Error as exc:
        _checked(page, platform, forum)
        raise EditorError("没有找到编辑器，请检查登录状态、平台提示和发帖权限") from exc
    _checked(page, platform, forum)
    if _text(title) or _text(body):
        raise EditorError("平台编辑器已有内容，为避免覆盖，已停止预填")
    _write(title, post["title"])
    _write(body, post["body"], paragraph=platform == "xiaohongshu")
    verify(page, post)


def _receipt(page: Page, platform: str, save: bool) -> tuple[str, str]:
    until = time.monotonic() + 12
    while time.monotonic() < until:
        if page.is_closed() or not on_site(page.url, platform):
            break
        if save:
            if page.get_by_text(SAVED).first.is_visible():
                return "saved", "平台已提示草稿保存成功，未公开发布"
        else:
            if page.get_by_text(REVIEW).first.is_visible():
                return "review", "平台已接收，正在审核"
            if page.get_by_text(SUCCESS).first.is_visible():
                return "published", "平台已提示发布成功"
        page.wait_for_timeout(300)
    return UNKNOWN


def _check_zhihu(page: Page, post: dict) -> tuple[str, str]:
    # 空白编辑页也显示「刚刚 · 草稿」。仅回读已分配文章编号的编辑页。
    if not ZH_EDIT.fullmatch(page.url):
        try:
            page.wait_for_url(ZH_EDIT, timeout=5000, wait_until="commit")
        except Error:
            return _receipt(page, "zhihu", True)
    url = page.url
    if not ZH_EDIT.fullmatch(url):
        return UNKNOWN
    check = page.context.new_page()
    try:
        check.goto(url, wait_until="domcontentloaded", timeout=20000)
        for field in _fields(check, "zhihu"):
            field.wait_for(timeout=8000)
        if check.url != url:
            return UNKNOWN
        verify(check, post)
        verify(page, post)
        return "saved", "已重新打开知乎草稿并核对标题和正文，未公开发布"
    except (Error, EditorError):
        return UNKNOWN
    finally:
        check.close()


def _xhs_draft(check: Page, title: str, started: float) -> tuple[str, str]:
    """只读检查图文草稿。列表中没有正文，不打开草稿编辑页。"""
    check.set_default_timeout(6000)
    check.goto(editor_url("xiaohongshu"), wait_until="domcontentloaded", timeout=20000)
    _checked(check, "xiaohongshu", "")
    check.locator(".draft-title:visible").click()
    check.get_by_text(re.compile(r"^图文笔记[（(]\d+[）)]$")).filter(visible=True).click()
    label = check.locator(".draft-title-text").filter(has_text=re.compile(r"^" + re.escape(title) + r"$"))
    item = check.locator(".draft-item:visible").filter(has=label)
    try:
        item.first.wait_for()
    except Error:
        return "unknown", "图文草稿箱尚未显示这个标题，请稍后核对，勿重复预填"
    if item.count() != 1:
        return "unknown", "小红书草稿箱有多个同名稿件，请按保存时间人工核对"
    stamp = item.locator(".draft-time").inner_text().removeprefix("保存于").strip()
    saved = time.mktime(time.strptime(stamp, "%Y-%m-%d %H:%M:%S"))
    if not int(started) <= saved <= time.time():
        return "unknown", "同名草稿的保存时间与本次操作不符，请人工核对"
    cover = item.locator("img")
    cover.scroll_into_view_if_needed()
    try:
        check.wait_for_function("img => img.complete && img.naturalWidth > 0",
                                arg=cover.element_handle(), timeout=3500)
    except Error:
        return "unknown", "已找到图文草稿，但未确认封面加载成功，请人工核对"
    _checked(check, "xiaohongshu", "")
    return "saved", "已在小红书本机草稿箱核对标题、保存时间和封面加载状态，未公开发布。清除浏览器数据会删除草稿"


def _check_xhs(page: Page, post: dict, started: float) -> tuple[str, str]:
    check = page.context.new_page()
    try:
        result = _xhs_draft(check, post["title"], started)
        if result[0] == "unknown" and time.time() - started < 30:
            # 自动暂存与打开列表可能同时发生，仅刷新列表，绝不重新提交。
            page.wait_for_timeout(3000)
            result = _xhs_draft(check, post["title"], started)
        verify(page, post)
        return result
    except (Error, EditorError, ValueError, OverflowError):
        return UNKNOWN
    finally:
        check.close()


def submit(page: Page, post: dict, action: str, *, started: float | None = None) -> tuple[str, str]:
    if action not in ("publish", "save"):
        raise EditorError("无效的提交操作")
    platform = post["platform"]
    save = action == "save"
    if save and platform == "tieba":
        raise EditorError("贴吧编辑页未提供保存草稿功能")
    verify(page, post)
    if save and platform == "zhihu":
        # 知乎写文章使用自动保存，不点击发布按钮。
        return _check_zhihu(page, post)
    if not save and (page.get_by_text(SUCCESS).filter(visible=True).count() or page.get_by_text(REVIEW).filter(visible=True).count()):
        raise EditorError("编辑页已出现发布回执，请先核对平台记录")
    labels = re.compile(r"^(暂存离开|保存草稿|存草稿|存入草稿箱|暂存)$" if save else r"^发布$")
    buttons = page.get_by_role("button", name=labels).filter(visible=True)
    if not buttons.count():
        buttons = page.get_by_text(labels).filter(visible=True)
    if save and platform == "xiaohongshu" and not buttons.count() and started is not None:
        return _check_xhs(page, post, started)
    if buttons.count() != 1 or not buttons.first.is_enabled():
        raise EditorError("未找到唯一可用的提交按钮，请检查专用窗口里的必填项")
    if save and page.get_by_text(SAVED).filter(visible=True).count():
        return "saved", "页面已有保存提示，请到草稿箱核对，未重复点击"
    buttons.first.click(timeout=5000)
    if platform == "zhihu" and not save:
        # 首次点击可以打开发布设置。只处理明确的二次确认，不代选声明或协议。
        confirm = page.get_by_role("button", name=re.compile(r"^(确认发布|确定发布|立即发布)$"))
        try:
            confirm.first.wait_for(timeout=2000)
        except Error:
            pass
        if confirm.count() == 1 and confirm.is_visible() and confirm.is_enabled():
            _checked(page, platform, post["forum"])
            confirm.click()
    return _receipt(page, platform, save)
