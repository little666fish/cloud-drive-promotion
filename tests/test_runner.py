"""一轮完整流水线的集成测试（采集用桩，不访问网络）。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from quark_promo import config, db, repo, runner  # noqa: E402
from quark_promo.config import DEFAULT_CONFIG, Settings, _deep_merge  # noqa: E402
from quark_promo.models import RawItem  # noqa: E402
from quark_promo.publishers import export as export_mod  # noqa: E402
from quark_promo.publishers import local_site as local_site_mod  # noqa: E402

ITEMS = [
    RawItem(
        "github",
        "langgenius/dify",
        "https://github.com/langgenius/dify",
        "Build agentic workflows with AI model and tool support.",
        ["ai", "agent"],
    ),
    RawItem(
        "hackernews",
        "OpenCode - open source AI coding agent",
        "https://opencode.ai/",
        "The open source AI coding agent for the terminal.",
        ["coding"],
    ),
]


class RunnerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        # resolve() 消除 Windows 8.3 短路径（ADMINI~1），否则 export._resolve_base 的越界校验会误判。
        base = Path(self.tmp.name).resolve()
        self._orig_db = db.DB_PATH
        self._orig_cards = runner.CARD_DIR
        self._orig_public = runner.PUBLIC_DIR
        self._orig_ls_public = local_site_mod.PUBLIC_DIR
        self._orig_export_root = export_mod.ROOT
        self._real_output = config.ROOT / "output"
        self._real_output_before = self._snapshot(self._real_output)
        db.DB_PATH = base / "test.db"
        db.init_db(db.DB_PATH)
        runner.CARD_DIR = base / "cards"
        runner.CARD_DIR.mkdir()
        public_dir = base / "public"
        public_dir.mkdir()
        runner.PUBLIC_DIR = public_dir
        local_site_mod.PUBLIC_DIR = public_dir
        export_mod.ROOT = base

        self.settings = Settings(
            _deep_merge(
                DEFAULT_CONFIG,
                {
                    "llm": {"api_key": ""},
                    "schedule": {"enabled": False},
                    "channels": {
                        "local_site": {"enabled": True},
                        "export": {"enabled": True},
                    },
                },
            ),
            base / "config.json",
        )
        repo.create_resource(
            {
                "title": "AI 工具与效率软件合集",
                "keywords": "AI,工具,开源,自动化,agent,模型",
                "share_url": "https://pan.quark.cn/s/integration",
                "share_code": "8k2d",
                "category": "AI 工具",
                "active": 1,
            }
        )

    def tearDown(self) -> None:
        db.DB_PATH = self._orig_db
        runner.CARD_DIR = self._orig_cards
        runner.PUBLIC_DIR = self._orig_public
        local_site_mod.PUBLIC_DIR = self._orig_ls_public
        export_mod.ROOT = self._orig_export_root
        self.tmp.cleanup()
        added = self._snapshot(self._real_output) - self._real_output_before
        self.assertEqual(
            sorted(added), [], "测试往仓库真实 output/ 写了文件，导出目录没有隔离"
        )

    @staticmethod
    def _snapshot(directory: Path) -> set[Path]:
        return set(directory.rglob("*")) if directory.exists() else set()

    def _run_once(self) -> dict:
        with patch.object(runner, "collect", lambda settings, on_event: list(ITEMS)):
            run_id, _ = runner.PipelineRunner(self.settings).run("manual")
        return repo.get_run(run_id) or {}

    def test_full_run_produces_drafts_cards_and_publishes(self) -> None:
        run = self._run_once()
        self.assertEqual(run["status"], "success")
        self.assertEqual(run["drafts"], 8)          # 2 素材 × 4 平台
        self.assertEqual(run["published"], 1)       # 资源站重建
        self.assertEqual(run["failed"], 0)

        drafts = repo.list_drafts("day", None, size=50)
        self.assertEqual(drafts["total"], 8)
        for item in drafts["items"]:
            card = runner.CARD_DIR / Path(item["image_path"]).name
            self.assertTrue(card.exists(), f"缺卡片图 {card}")
            self.assertGreater(card.stat().st_size, 10_000)

        detail = repo.get_draft(drafts["items"][0]["id"]) or {}
        self.assertIn("pan.quark.cn", detail["body"])
        self.assertEqual(detail["provider"], "template")

        overview = repo.overview("day", None)
        self.assertEqual(overview["generated"], 8)
        self.assertEqual(overview["manual"], 8)
        self.assertEqual(overview["links_reached"], 1)

        platforms = {p["key"]: p for p in repo.platform_stats("day", None)}
        self.assertEqual(platforms["site"]["published"], 1)
        self.assertEqual(platforms["zhihu"]["manual"], 2)

    def test_second_run_reuses_nothing_and_skips_unchanged_site(self) -> None:
        self._run_once()
        second = self._run_once()
        self.assertEqual(second["drafts"], 0)
        self.assertEqual(second["published"], 0)  # 资源未变化，不再重复记一次投放
        self.assertIn("素材", second["note"])
        self.assertEqual(repo.list_drafts("day", None, size=50)["total"], 8)

    def test_social_exports_are_manual_even_with_wechat_enabled(self) -> None:
        """公众号开关不能让其他平台的本地导出计为远程发布。"""
        platforms = ["tieba", "xiaohongshu", "zhihu"]
        self.settings.data["content_platforms"] = platforms
        self.settings.channel("local_site")["enabled"] = False
        self.settings.channel("wechat_mp")["enabled"] = True
        with patch.object(runner, "ROOT", export_mod.ROOT), \
             patch.object(runner.get_publisher("wechat_mp"), "publish") as wechat:
            run = self._run_once()
        wechat.assert_not_called()
        self.assertEqual((run["drafts"], run["published"], run["failed"]), (6, 0, 0))
        counts = {platform: 0 for platform in platforms}
        for row in repo.list_drafts("day", None, size=50)["items"]:
            draft = repo.get_draft(row["id"])
            receipt, = draft["publishes"]
            self.assertEqual((receipt["channel"], receipt["status"]), ("export", "manual"))
            self.assertFalse(receipt["url"])
            folder = config.ROOT / receipt["target"]
            self.assertTrue(folder.is_relative_to(export_mod.ROOT))
            meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["draft"]["platform"], row["platform"])
            content = (folder / "content.md").read_text(encoding="utf-8")
            for key in ("share_url", "share_code"):
                self.assertIn(draft["resource"][key], content)
                self.assertEqual(meta["resource"][key], draft["resource"][key])
            self.assertEqual((folder / "card.png").read_bytes(),
                             (export_mod.ROOT / draft["image_path"]).read_bytes())
            counts[row["platform"]] += 1
        self.assertEqual(counts, dict.fromkeys(platforms, 2))

    def test_resaving_unchanged_resource_does_not_rebuild_site(self) -> None:
        """面板里原样保存一条资源不该算一次投放。"""
        self._run_once()
        resource = repo.list_resources()[0]
        repo.update_resource(
            int(resource["id"]),
            {
                "title": resource["title"],
                "keywords": resource["keywords"],
                "share_url": resource["share_url"],
                "share_code": resource["share_code"],
                "category": resource["category"],
                "note": resource["note"],
            },
        )
        with patch.object(runner, "collect", lambda settings, on_event: []):
            run_id, _ = runner.PipelineRunner(self.settings).run("manual")
        run = repo.get_run(run_id) or {}
        self.assertEqual(run["published"], 0)

    def test_site_rebuilds_when_resources_change(self) -> None:
        self._run_once()
        resource = repo.list_resources()[0]
        repo.update_resource(int(resource["id"]), {"title": "改名后的资源合集"})
        with patch.object(runner, "collect", lambda settings, on_event: []):
            run_id, _ = runner.PipelineRunner(self.settings).run("manual")
        run = repo.get_run(run_id) or {}
        self.assertEqual(run["published"], 1)
        page = runner.PUBLIC_DIR / "index.html"
        self.assertIn("改名后的资源合集", page.read_text(encoding="utf-8"))

    def test_site_rebuilds_when_template_changes(self) -> None:
        """模板或样式升级后，即使资源未变也应重建资源站。"""
        self._run_once()
        with patch.object(local_site_mod, "_TEMPLATE_HASH", "changed"), patch.object(
            runner, "collect", lambda settings, on_event: []
        ):
            run_id, _ = runner.PipelineRunner(self.settings).run("manual")
        run = repo.get_run(run_id) or {}
        self.assertEqual(run["published"], 1)

    def test_site_rebuilds_when_note_changes(self) -> None:
        """备注属于渲染内容，变化应触发重建并写进页面。"""
        self._run_once()
        resource = repo.list_resources()[0]
        repo.update_resource(int(resource["id"]), {"note": "新的备注"})
        with patch.object(runner, "collect", lambda settings, on_event: []):
            run_id, _ = runner.PipelineRunner(self.settings).run("manual")
        run = repo.get_run(run_id) or {}
        self.assertEqual(run["published"], 1)
        page = runner.PUBLIC_DIR / "index.html"
        self.assertIn("新的备注", page.read_text(encoding="utf-8"))

    def test_run_without_resources_fails_cleanly(self) -> None:
        for row in repo.list_resources():
            repo.delete_resource(int(row["id"]))
        run = self._run_once()
        self.assertEqual(run["status"], "failed")
        self.assertIn("资源库为空", run["note"])


if __name__ == "__main__":
    unittest.main()
