"""数据层与统计口径的单元测试：python -m unittest discover -s tests -v"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from quark_promo import db, repo  # noqa: E402
from quark_promo.config import Settings, _deep_merge, DEFAULT_CONFIG  # noqa: E402


class RepoTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"
        self._original = db.DB_PATH
        db.DB_PATH = self.db_path
        db.init_db(self.db_path)

    def tearDown(self) -> None:
        db.DB_PATH = self._original
        self.tmp.cleanup()

    # ---------------------------------------------------------- 工具

    def seed_resource(self, title: str = "AI 工具合集", keywords: str = "AI,工具") -> int:
        row = repo.create_resource(
            {
                "title": title,
                "keywords": keywords,
                "share_url": "https://pan.quark.cn/s/abc",
                "share_code": "1234",
                "category": "AI",
                "active": 1,
            }
        )
        return int(row["id"])

    def seed_draft(self, created_at: str, platform: str = "zhihu", status: str = "generated") -> int:
        with db.session() as conn:
            cur = conn.execute(
                """INSERT INTO drafts (run_id, candidate_id, resource_id, platform, title, body,
                                       hashtags, image_path, provider, model, status, error, created_at)
                   VALUES (1, NULL, 1, ?, '标题', '正文', '', '', 'template', '', ?, '', ?)""",
                (platform, status, created_at),
            )
            return int(cur.lastrowid or 0)

    def seed_publish(self, draft_id: int, created_at: str, platform: str = "zhihu",
                     channel: str = "export", status: str = "success") -> None:
        with db.session() as conn:
            conn.execute(
                """INSERT INTO publishes (draft_id, platform, channel, target, url, status,
                                          error, latency_ms, created_at)
                   VALUES (?, ?, ?, '', '', ?, '', 10, ?)""",
                (draft_id, platform, channel, status, created_at),
            )

    # ---------------------------------------------------------- 资源

    def test_resource_crud(self) -> None:
        resource_id = self.seed_resource()
        self.assertEqual(repo.count_active_resources(), 1)
        updated = repo.update_resource(resource_id, {"title": "新标题", "active": 0})
        self.assertEqual(updated["title"], "新标题")
        self.assertEqual(repo.count_active_resources(), 0)
        self.assertTrue(repo.delete_resource(resource_id))
        self.assertIsNone(repo.get_resource(resource_id))

    def test_import_resources_skips_invalid(self) -> None:
        created = repo.import_resources(
            [
                {"title": "A", "share_url": "https://pan.quark.cn/s/a"},
                {"title": "", "share_url": "https://pan.quark.cn/s/b"},
            ]
        )
        self.assertEqual(created, 1)

    # ---------------------------------------------------------- 统计

    def test_default_window_follows_database_date(self) -> None:
        self.seed_draft("2030-01-01T00:05:00")
        with patch.object(repo, "today_str", return_value="2030-01-01"):
            for anchor in (None, "", "invalid"):
                self.assertEqual(repo.overview("day", anchor)["generated"], 1)
            self.assertEqual(repo.overview("day", "2029-12-31")["generated"], 0)

    def test_overview_counts_by_day(self) -> None:
        draft = self.seed_draft("2026-12-09T10:00:00")
        self.seed_draft("2026-12-09T11:00:00", status="failed")
        self.seed_publish(draft, "2026-12-09T10:05:00", status="success")
        self.seed_publish(draft, "2026-12-09T10:06:00", status="failed")
        self.seed_publish(draft, "2026-12-09T10:07:00", status="manual")
        self.seed_draft("2026-12-08T10:00:00")

        data = repo.overview("day", "2026-12-09")
        self.assertEqual(data["generated"], 1)
        self.assertEqual(data["draft_failed"], 1)
        self.assertEqual(data["published"], 1)
        self.assertEqual(data["failed"], 1)
        self.assertEqual(data["manual"], 1)
        self.assertEqual(data["success_rate"], 50.0)
        self.assertEqual(data["links_reached"], 1)

    def test_trend_day_buckets_24_hours(self) -> None:
        self.seed_draft("2026-12-09T09:00:00")
        self.seed_draft("2026-12-09T09:30:00")
        self.seed_publish(self.seed_draft("2026-12-09T14:00:00"), "2026-12-09T14:01:00")
        buckets = repo.trend("day", "2026-12-09")
        self.assertEqual(len(buckets), 24)
        self.assertEqual(buckets[9]["generated"], 2)
        self.assertEqual(buckets[14]["published"], 1)
        self.assertEqual(buckets[9]["label"], "09")

    def test_trend_month_and_year_buckets(self) -> None:
        self.seed_draft("2026-12-05T09:00:00")
        self.seed_draft("2026-12-31T23:00:00")
        month = repo.trend("month", "2026-12-15")
        self.assertEqual(len(month), 31)
        self.assertEqual(month[4]["generated"], 1)
        self.assertEqual(month[30]["generated"], 1)

        year = repo.trend("year", "2026-06-01")
        self.assertEqual(len(year), 12)
        self.assertEqual(year[11]["generated"], 2)
        self.assertEqual(year[11]["label"], "12月")

    def test_window_handles_bad_anchor(self) -> None:
        start, end, prefix, buckets = repo.window_bounds("day", "not-a-date")
        self.assertEqual(prefix, 13)
        self.assertEqual(len(buckets), 24)
        self.assertRegex(start, r"^\d{4}-\d{2}-\d{2}$")

    def test_platform_stats_merges_drafts_and_publishes(self) -> None:
        draft_a = self.seed_draft("2026-12-09T09:00:00", platform="zhihu")
        draft_b = self.seed_draft("2026-12-09T09:00:00", platform="wechat_mp")
        self.seed_publish(draft_a, "2026-12-09T09:01:00", platform="zhihu", status="success")
        self.seed_publish(draft_b, "2026-12-09T09:02:00", platform="wechat_mp", status="failed")
        stats = {item["key"]: item for item in repo.platform_stats("day", "2026-12-09")}
        self.assertEqual(stats["zhihu"]["generated"], 1)
        self.assertEqual(stats["zhihu"]["published"], 1)
        self.assertEqual(stats["wechat_mp"]["failed"], 1)
        self.assertEqual(stats["wechat_mp"]["label"], "微信公众号")

    def test_running_run_is_detectable(self) -> None:
        run_id = repo.create_run("manual")
        self.assertEqual(repo.find_running_run()["id"], run_id)
        repo.finish_run(run_id, "success", drafts=1)
        self.assertIsNone(repo.find_running_run())


class SettingsTest(unittest.TestCase):
    def test_masked_secret_is_preserved_on_replace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            settings = Settings(_deep_merge(DEFAULT_CONFIG, {}), path)
            settings.data["llm"]["api_key"] = "sk-real-secret-9999"
            settings.save()

            masked = settings.masked()
            self.assertNotIn("real", json.dumps(masked, ensure_ascii=False))
            settings.replace({"llm": {"api_key": masked["llm"]["api_key"]}})
            self.assertEqual(settings.data["llm"]["api_key"], "sk-real-secret-9999")

    def test_invalid_schedule_times_are_dropped(self) -> None:
        settings = Settings(_deep_merge(DEFAULT_CONFIG, {"schedule": {"times": ["08:30", "99:99", "bad"]}}))
        self.assertEqual(settings.schedule_times, ["08:30"])


if __name__ == "__main__":
    unittest.main()
