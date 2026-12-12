"""发布专用浏览器。只使用项目独立配置目录，不读取日常浏览器的登录信息。"""

from __future__ import annotations

import sys
from urllib.parse import urlencode, urlsplit

from .config import DATA_DIR

PROFILE = DATA_DIR / "publisher-profile"
SITES = {
    "tieba": "https://tieba.baidu.com/",
    "xiaohongshu": "https://creator.xiaohongshu.com/",
    "zhihu": "https://www.zhihu.com/",
}


def editor_url(platform: str, forum: str = "") -> str:
    if platform == "tieba":
        return SITES[platform] + "f?" + urlencode({"kw": forum})
    if platform == "xiaohongshu":
        return SITES[platform] + "publish/publish?target=image"
    if platform == "zhihu":
        return "https://zhuanlan.zhihu.com/write"
    raise ValueError("不支持的平台")


def on_site(url: str, platform: str) -> bool:
    parts = urlsplit(url)
    hosts = {urlsplit(SITES[platform]).hostname}
    if platform == "zhihu":
        hosts.add("zhuanlan.zhihu.com")
    return parts.scheme == "https" and parts.hostname in hosts and parts.port in (None, 443)


def launch(driver):
    return driver.chromium.launch_persistent_context(
        str(PROFILE), channel="msedge" if sys.platform == "win32" else None,
        headless=False, locale="zh-CN", no_viewport=True,
        accept_downloads=False, chromium_sandbox=True,
    )


def login():
    """供首次配置使用。由用户在各平台完成登录，关闭窗口后退出。"""
    from playwright.sync_api import Error, sync_playwright

    with sync_playwright() as driver:
        context = launch(driver)
        for index, (name, url) in enumerate(SITES.items()):
            page = context.pages[0] if index == 0 and context.pages else context.new_page()
            try:
                page.goto(url, wait_until="commit", timeout=20000)
                print(name, "已打开", flush=True)
            except Error as exc:
                print(name, type(exc).__name__, flush=True)
        print("请在发布专用窗口登录，完成后关闭该窗口。", flush=True)
        try:
            context.wait_for_event("close", timeout=0)
        except Error:
            if context.pages:
                raise


if __name__ == "__main__":
    login()
