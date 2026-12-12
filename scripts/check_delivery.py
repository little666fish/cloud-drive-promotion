"""指定夸克资源投放自检。默认仅本机，--wechat-draft 会为每条资源创建一篇真实草稿。"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import threading
import time
from datetime import datetime
from html import unescape
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from quark_promo import repo
from quark_promo.config import ROOT, Settings
from quark_promo.db import now_iso
from quark_promo.pipeline.card import render_card
from quark_promo.publishers import local_site
from quark_promo.publishers.export import ExportPublisher
from quark_promo.publishers.webhook import WebhookPublisher
from quark_promo.publishers.wechat_mp import WeChatError, WeChatMPPublisher


def build_draft(resource: dict, folder: Path) -> dict:
    url = resource["share_url"].strip()
    code = resource.get("share_code", "").strip()
    parts = urlsplit(url)
    if (parts.scheme != "https" or parts.netloc != "pan.quark.cn"
            or not parts.path.startswith("/s/") or not parts.path[3:]):
        raise SystemExit("请指定有效的夸克网盘分享链接")
    title = f"【推送测试】{resource['title'][:36]} {now_iso()[11:]}"
    body = f"仅用于核对草稿和分享信息，请勿发布。\n\n{resource['title']}\n\n{url}"
    if code:
        body += f"\n提取码：{code}"
    card = folder / "test.png"
    if not render_card(card, title=title, subtitle="草稿测试", lines=["仅供核对，请勿发布"],
                       share_url=url, share_code=code, platform="wechat_mp"):
        raise SystemExit("卡片生成失败")
    return {"id": 0, "title": title, "body": body, "platform": "wechat_mp",
            "created_at": now_iso(), "image_path": str(card)}


def check_resource(actual: dict, resource: dict) -> None:
    if any(actual.get(k) != resource.get(k) for k in ("share_url", "share_code")):
        raise SystemExit("分享链接或提取码与资源库不符")


def check_local(resource: dict, draft: dict, folder: Path) -> None:
    received = []

    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args):
            pass

    # 自检不加载正式渠道地址，也不通过系统代理转发私密链接。
    with HTTPServer(("127.0.0.1", 0), Receiver) as server:
        url = f"http://127.0.0.1:{server.server_port}/test"
        settings = Settings({"channels": {"export": {"dir": str(folder / "output")},
                                          "webhook": {"urls": [url], "timeout": 5}}})
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with patch.dict(os.environ, {"NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}):
                receipt = WebhookPublisher().publish(draft=draft, resource=resource, settings=settings)
        finally:
            server.shutdown()
            worker.join()
    if not receipt.ok or len(received) != 1 or received[0].get("body") != draft["body"]:
        raise SystemExit(f"本机 Webhook 实收异常，{receipt.message}")
    check_resource(received[0], resource)
    print(f"本机 Webhook 127.0.0.1:{server.server_port} 实收 1 次，正文、链接和提取码一致")

    with patch.object(local_site, "PUBLIC_DIR", folder / "site"):
        site = local_site.LocalSitePublisher().rebuild([resource], settings)
    if not site.ok:
        raise SystemExit(site.message)
    item, = json.loads((folder / "site/data.json").read_text(encoding="utf-8"))["resources"]
    check_resource(item, resource)
    if resource["share_url"] not in unescape((folder / "site/index.html").read_text(encoding="utf-8")):
        raise SystemExit("资源站缺少链接")
    result = ExportPublisher().publish(draft=draft, resource=resource, settings=settings)
    if result.status != "manual":
        raise SystemExit(result.message)
    meta, = (folder / "output").rglob("meta.json")
    check_resource(json.loads(meta.read_text(encoding="utf-8"))["resource"], resource)
    if (meta.parent / "card.png").read_bytes() != Path(draft["image_path"]).read_bytes():
        raise SystemExit("导出图片不一致")
    if draft["body"] not in (meta.parent / "content.md").read_text(encoding="utf-8"):
        raise SystemExit("导出正文不一致")
    print("临时资源站、导出正文、元数据和卡片核对通过")


def check_wechat(resource: dict, draft: dict, settings: Settings,
                 publisher: WeChatMPPublisher | None = None) -> None:
    publisher = publisher or WeChatMPPublisher()
    result = publisher.publish(draft=draft, resource=resource, settings=settings)
    if not result.ok:
        raise SystemExit(result.message)
    print("已收到微信草稿编号，不再重复创建")
    try:
        article = publisher.read_draft(settings, result.target.removeprefix("draft:"))
    except WeChatError as exc:
        raise SystemExit(f"草稿已创建，回读失败，请到草稿箱核对。{exc}") from exc
    content = unescape(str(article.get("content") or ""))
    if (article.get("title") != draft["title"] or resource["share_url"] not in content
            or (resource.get("share_code") and f"提取码：{resource['share_code']}" not in content)):
        raise SystemExit("草稿已创建，标题、链接或提取码回读不一致，请到草稿箱核对")
    print("微信草稿回读通过，标题、链接及提取码一致")


def wait_until(target: datetime) -> None:
    """一次性任务以北京时间为准，不修改应用的每日调度。"""
    while True:
        remaining = (target - datetime.now(target.tzinfo)).total_seconds()
        if remaining < -60:
            raise SystemExit("已错过计划时间超过一分钟，取消本次投递")
        if remaining <= 0:
            return
        time.sleep(min(remaining, 10))


def run_batch(ids: list[int], wechat: bool, target: datetime | None) -> int:
    ids = list(dict.fromkeys(ids))
    settings = Settings.load() if wechat else None
    if target:
        if target <= datetime.now(target.tzinfo):
            raise SystemExit("请指定未来的北京时间")
        snapshot = {rid: repo.get_resource(rid) for rid in ids}
        if wechat and not settings.channel_enabled("wechat_mp"):
            raise SystemExit("公众号渠道未启用，定时测试取消")
        print(f"{now_iso()} 等待 {target.isoformat()}，资源 ID {ids}", flush=True)
        wait_until(target)
        if wechat:
            current = Settings.load()
            if not current.channel_enabled("wechat_mp") or current.channel("wechat_mp").get("appid") != settings.channel("wechat_mp").get("appid"):
                raise SystemExit("公众号已关闭或账号已变更，定时测试取消")
            settings = current
    publisher = WeChatMPPublisher() if wechat else None
    base = ROOT / "logs"
    base.mkdir(exist_ok=True)
    failed = 0
    for rid in ids:
        print(f"{now_iso()} 开始测试资源 {rid}", flush=True)
        try:
            resource = repo.get_resource(rid)
            if not resource or not resource["active"]:
                raise SystemExit("资源不存在或已停用")
            if target and resource != snapshot[rid]:
                raise SystemExit("预约后资源发生变化，跳过本条")
            with tempfile.TemporaryDirectory(dir=base) as tmp:
                folder = Path(tmp).resolve()
                draft = build_draft(resource, folder)
                if wechat:
                    check_wechat(resource, draft, settings, publisher)
                else:
                    check_local(resource, draft, folder)
        except (SystemExit, Exception) as exc:
            failed += 1
            detail = str(exc) if isinstance(exc, SystemExit) else type(exc).__name__
            print(f"{now_iso()} 资源 {rid} 失败，{detail}", flush=True)
        else:
            print(f"{now_iso()} 资源 {rid} 核对通过", flush=True)
    print(f"{now_iso()} 完成 {len(ids)} 条，失败 {failed} 条", flush=True)
    return int(bool(failed))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resource-id", required=True, type=int, nargs="+", help="一个或多个已启用的夸克资源 ID")
    parser.add_argument("--at", help="一次性执行的北京时间，格式 YYYY-MM-DDTHH:MM")
    parser.add_argument("--wechat-draft", action="store_true", help="单独上传永久封面并写入微信草稿箱，不群发")
    args = parser.parse_args()
    target = None
    if args.at:
        try:
            target = datetime.strptime(args.at, "%Y-%m-%dT%H:%M").replace(tzinfo=ZoneInfo("Asia/Shanghai"))
        except ValueError:
            parser.error("--at 需要 YYYY-MM-DDTHH:MM 格式的北京时间")
    raise SystemExit(run_batch(args.resource_id, args.wechat_draft, target))


if __name__ == "__main__":
    main()
