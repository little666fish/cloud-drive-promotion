"""夸克网盘 CLI 封装的纯函数测试（不联网、不启动子进程）。"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from quark_promo import quarkdrive  # noqa: E402
from quark_promo.config import DEFAULT_CONFIG, Settings, _deep_merge  # noqa: E402


class ParseTest(unittest.TestCase):
    def test_last_json_skips_noise(self) -> None:
        stdout = "启动中...\n{\"code\":1,\"msg\":\"first\"}\n提示信息\n{\"code\":0,\"msg\":\"ok\"}\n"
        payload = quarkdrive._last_json(stdout)
        self.assertEqual(payload, {"code": 0, "msg": "ok"})

    def test_last_json_returns_none_for_garbage(self) -> None:
        self.assertIsNone(quarkdrive._last_json("not json at all"))

    def test_collect_files_handles_nested_lists(self) -> None:
        payload = {
            "code": 0,
            "data": {
                "file_list": [
                    {"fid": "a1", "file_name": "资料", "dir": True, "include_items": 12},
                    {"fid": "a2", "file_name": "readme.txt", "dir": False, "size": 2048},
                ]
            },
        }
        found = quarkdrive._collect_files(payload)
        self.assertEqual({item["fid"] for item in found}, {"a1", "a2"})

    def test_normalize_file(self) -> None:
        directory = quarkdrive._normalize_file(
            {"fid": 7, "file_name": "考研资料", "dir": True, "include_items": 30}
        )
        self.assertTrue(directory["is_dir"])
        self.assertEqual(directory["name"], "考研资料")
        self.assertEqual(directory["child_count"], 30)

        plain = quarkdrive._normalize_file({"fid": "9", "name": "a.pdf", "file_type": 1, "size": "1024"})
        self.assertFalse(plain["is_dir"])
        self.assertEqual(plain["size"], 1024)

    def test_normalize_real_quark_shape(self) -> None:
        # 官方 CLI 真实输出：filename / file_type "0" / includeItems / 毫秒时间戳
        row = quarkdrive._normalize_file(
            {
                "fid": "~1abc|xyz",
                "filename": "文档工具",
                "file_type": "0",
                "size": "0",
                "updated_at": 1704067200000,
                "includeItems": 4,
            }
        )
        self.assertTrue(row["is_dir"])
        self.assertEqual(row["name"], "文档工具")
        self.assertEqual(row["child_count"], 4)
        self.assertRegex(row["updated_at"], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")

    def test_read_jsonl_ignores_broken_lines(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "browse.jsonl"
            path.write_text(
                "\ufeff" + json.dumps({"fid": "1", "file_name": "A", "dir": True}) + "\n"
                "not json\n"
                + json.dumps({"data": {"file_list": [{"fid": "2", "file_name": "B", "dir": False}]}}) + "\n",
                encoding="utf-8",
            )
            found = quarkdrive._read_jsonl(path)
        self.assertEqual({item["fid"] for item in found}, {"1", "2"})


class KeywordTest(unittest.TestCase):
    def test_normalize_user_nested_shape(self) -> None:
        data = quarkdrive._normalize_user(
            {
                "vipInfo": {"vipType": "NORMAL", "used": 2147483648, "capacity": 10737418240},
                "userInfo": {"nickname": "示例用户"},
            }
        )
        self.assertEqual(data["nickname"], "示例用户")
        self.assertEqual(data["member"], "普通用户")
        self.assertEqual(data["total"], "10.0 GB")
        self.assertTrue(data["used"].endswith("GB"))

    def test_keywords_from_name(self) -> None:
        value = quarkdrive.keywords_from_name("2026 考研英语资料（真题+单词）")
        parts = value.split(",")
        self.assertIn("2026 考研英语资料（真题+单词）", parts)
        self.assertLessEqual(len(parts), 8)
        self.assertEqual(len(parts), len({part.lower() for part in parts}))

    def test_keywords_keeps_ascii_words(self) -> None:
        value = quarkdrive.keywords_from_name("AI Tools 合集")
        self.assertIn("AI", value)
        self.assertIn("Tools", value)


class StatusTest(unittest.TestCase):
    def test_status_reports_missing_cli(self) -> None:
        settings = Settings(
            _deep_merge(DEFAULT_CONFIG, {"quark": {"cli_path": "vendor/does-not-exist.cjs"}})
        )
        data = quarkdrive.status(settings, use_cache=False)
        self.assertFalse(data["installed"])
        self.assertFalse(data["logged_in"])
        self.assertIn("未安装", data["message"])


if __name__ == "__main__":
    unittest.main()
