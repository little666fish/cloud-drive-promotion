"""端到端冒烟测试：对一个正在运行的服务跑完整链路。

    python scripts/smoke_test.py
    python scripts/smoke_test.py --base http://127.0.0.1:8899 --wait 300
"""

from __future__ import annotations

import argparse
import sys
import time

import httpx

PASS: list[str] = []
FAIL: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        PASS.append(name)
        print(f"  PASS  {name} {detail}")
    else:
        FAIL.append(name)
        print(f"  FAIL  {name} {detail}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8899")
    parser.add_argument("--wait", type=int, default=300)
    args = parser.parse_args()
    base = args.base.rstrip("/")

    with httpx.Client(base_url=base, timeout=30) as client:
        print("1. 健康检查")
        health = client.get("/api/health").json()
        check("health.ok", bool(health.get("ok")), str(health.get("version")))
        check("调度有下次执行时间", bool(health.get("scheduler", {}).get("next_run")),
              str(health.get("scheduler", {}).get("next_run")))

        print("2. 资源库")
        items = client.get("/api/resources").json()["items"]
        if not items:
            created = client.post(
                "/api/resources",
                json={
                    "title": "示例资源：AI 工具与效率软件合集",
                    "keywords": "AI,工具,开源,效率,自动化,agent,open source,cli,productivity,模型",
                    "share_url": "https://pan.quark.cn/s/smoke-test-demo",
                    "share_code": "8k2d",
                    "category": "AI 工具",
                    "note": "示例资源，请替换成你自己的夸克分享链接",
                },
            )
            check("创建资源", created.status_code == 200, str(created.status_code))
            items = client.get("/api/resources").json()["items"]
        check("资源库非空", len(items) > 0, f"{len(items)} 条")

        print("3. 触发运行")
        trigger = client.post("/api/run-now").json()
        run_id = trigger.get("run_id")
        check("run-now 返回 run_id", bool(run_id), str(trigger))

        print("4. 等待运行结束")
        deadline = time.time() + args.wait
        run: dict = {}
        while time.time() < deadline:
            payload = client.get(f"/api/runs/{run_id}").json()
            run = payload.get("run", {})
            if run.get("status") != "running":
                break
            time.sleep(3)
        check("运行已结束", run.get("status") in {"success", "partial", "failed"}, str(run.get("status")))
        exhausted = int(run.get("drafts", 0)) == 0
        if exhausted:
            # 同一批素材当天已用过时，第二轮不产出新稿是预期行为
            check("无新素材时优雅结束", "素材" in (run.get("note") or ""), str(run.get("note")))
            check("无新素材仍重建资源站", int(run.get("published", 0)) > 0, f"published={run.get('published')}")
        else:
            check("产出草稿", int(run.get("drafts", 0)) > 0, f"drafts={run.get('drafts')}")
            check("投放有成功记录", int(run.get("published", 0)) > 0, f"published={run.get('published')}")
        events = client.get(f"/api/runs/{run_id}").json().get("events", [])
        check("事件流非空", len(events) > 0, f"{len(events)} 条")

        print("5. 稿件与卡片图")
        drafts = client.get("/api/drafts", params={"range": "day", "size": 5}).json()
        check("当天有稿件", int(drafts.get("total", 0)) > 0, f"total={drafts.get('total')}")
        if drafts.get("items"):
            draft_id = drafts["items"][0]["id"]
            detail = client.get(f"/api/drafts/{draft_id}").json()
            check("正文非空", len(detail.get("body", "")) > 20, f"{len(detail.get('body', ''))} 字")
            check("包含分享链接", "pan.quark.cn" in detail.get("body", ""))
            check("有配图", bool(detail.get("image_url")), detail.get("image_url", ""))
            check("配图路径规范", "\\" not in detail.get("image_url", ""), detail.get("image_url", ""))
            if detail.get("image_url"):
                image = client.get(detail["image_url"])
                check("配图可访问", image.status_code == 200 and len(image.content) > 10_000,
                      f"{image.status_code} {len(image.content)} bytes")

        print("6. 统计口径")
        overview = client.get("/api/stats/overview", params={"range": "day"}).json()
        check("生成数 > 0", int(overview.get("generated", 0)) > 0, str(overview.get("generated")))
        check("成功数 > 0", int(overview.get("published", 0)) > 0, str(overview.get("published")))
        trend = client.get("/api/stats/trend", params={"range": "day"}).json()
        check("趋势 24 桶", len(trend.get("buckets", [])) == 24, str(len(trend.get("buckets", []))))
        month = client.get("/api/stats/overview", params={"range": "month"}).json()
        check("月视图可用", month.get("range") == "month", str(month.get("window_label")))
        platforms = client.get("/api/stats/platforms", params={"range": "day"}).json()
        check("平台分布非空", len(platforms.get("items", [])) > 0, str(len(platforms.get("items", []))))

        print("7. 资源站与渠道")
        site = client.get("/public/index.html")
        check("资源站可访问", site.status_code == 200 and len(site.text) > 500, str(site.status_code))
        if items:
            check("资源站含资源标题", items[0]["title"] in site.text)
        channels = client.get("/api/channels").json()
        check("渠道清单非空", len(channels.get("items", [])) > 0, str(len(channels.get("items", []))))

        print("8. 面板首页")
        page = client.get("/")
        check("首页可访问", page.status_code == 200 and "html" in page.text.lower(), str(page.status_code))
        for asset in ("/static/style.css", "/static/js/app.js"):
            resp = client.get(asset)
            check(f"静态资源 {asset}", resp.status_code == 200, str(resp.status_code))

        print("9. 设置回写与批量导入")
        current = client.get("/api/settings").json()["settings"]
        original_times = list(current["schedule"]["times"])
        probe = ["09:15", "18:45", "21:05"]
        payload = {**current, "schedule": {**current["schedule"], "times": probe}}
        saved = client.put("/api/settings", json={"payload": payload}).json()
        jobs = [job["time"] for job in saved.get("scheduler", {}).get("jobs", [])]
        check("调度时间已重建", jobs == probe, str(jobs))
        restored = {**current, "schedule": {**current["schedule"], "times": original_times}}
        back = client.put("/api/settings", json={"payload": restored}).json()
        check("调度时间可还原", [j["time"] for j in back["scheduler"]["jobs"]] == original_times)
        masked = client.get("/api/settings").json()["settings"]["llm"]["api_key"]
        check("密钥不被明文回传", not masked or "****" in masked, masked or "空")

        csv_text = (
            "title,keywords,share_url,share_code,category\n"
            "导入测试资源,测试导入,https://pan.quark.cn/s/import-test,ab12,测试\n"
        )
        imported = client.post("/api/resources/import", json={"text": csv_text, "format": "auto"}).json()
        check("CSV 导入成功", imported.get("created") == 1, str(imported))
        leftovers = [r for r in client.get("/api/resources").json()["items"] if r["title"] == "导入测试资源"]
        check("导入资源可查到", len(leftovers) == 1)
        for row in leftovers:
            client.delete(f"/api/resources/{row['id']}")
        remaining = [r for r in client.get("/api/resources").json()["items"] if r["title"] == "导入测试资源"]
        check("导入资源可删除", not remaining)

    print()
    print(f"通过 {len(PASS)} 项，失败 {len(FAIL)} 项")
    if FAIL:
        print("失败项：" + "、".join(FAIL))
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())
