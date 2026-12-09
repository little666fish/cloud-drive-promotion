"""匹配打分的单元测试：python -m unittest tests.test_matcher -v"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from quark_promo.models import RawItem  # noqa: E402
from quark_promo.pipeline.matcher import best_match  # noqa: E402

AI_RESOURCE = {
    "id": 1,
    "title": "AI 工具与效率软件合集",
    "category": "AI 工具",
    # 故意中英混写，验证同义词分组与多词短语
    "keywords": "AI,工具,开源,效率,自动化,agent,open source,cli,productivity,模型",
}
EXAM_RESOURCE = {
    "id": 2,
    "title": "考研英语资料合集",
    "category": "学习资料",
    "keywords": "考研,英语,真题,单词,学习,资料",
}


def item(title: str, summary: str = "", tags: list[str] | None = None) -> RawItem:
    return RawItem("github", title, "https://example.com/x", summary, tags or [])


class MatcherTest(unittest.TestCase):
    def test_english_repo_matches_chinese_resource(self) -> None:
        repo = item(
            "langgenius/dify",
            "Build Agentic workflows with rich AI model and tool support, self-hosted.",
            ["ai", "agent"],
        )
        resource, score = best_match([AI_RESOURCE, EXAM_RESOURCE], repo)
        self.assertEqual(resource["id"], 1)
        self.assertGreaterEqual(score, 0.34)

    def test_hyphen_and_plural_are_normalized(self) -> None:
        from quark_promo.pipeline.matcher import _hit, _normalize

        self.assertTrue(_hit(_normalize("an open source ai tool"), "open source"))
        self.assertTrue(_hit(_normalize("an open-source collection of ai tools"), "tool"))
        self.assertTrue(_hit(_normalize("an open-source collection of ai tools"), "open source"))
        self.assertFalse(_hit(_normalize("a toolset"), "tool"))

    def test_multiword_keyword_is_not_split(self) -> None:
        # 「open source」若被拆成两个关键词，命中率会被稀释
        repo = item("x/y", "An open source project.", [])
        resource, score = best_match([{"id": 9, "title": "", "keywords": "open source"}], repo)
        self.assertEqual(resource["id"], 9)
        self.assertAlmostEqual(score, 0.65, places=2)

    def test_alias_groups_do_not_dilute_score(self) -> None:
        # 中英同义关键词属同一组，重复写不应把命中率摊薄
        duplicated = {"id": 3, "title": "", "keywords": "工具,tool,开源,open source,opensource"}
        repo = item("a/b", "An open source tool.", [])
        _, score = best_match([duplicated], repo)
        self.assertAlmostEqual(score, 0.65, places=2)

    def test_chinese_material_matches_chinese_resource(self) -> None:
        material = item("2027 考研英语真题高频词汇整理", "包含近十年真题和单词表")
        resource, score = best_match([AI_RESOURCE, EXAM_RESOURCE], material)
        self.assertEqual(resource["id"], 2)
        self.assertGreaterEqual(score, 0.34)

    def test_unrelated_material_scores_zero(self) -> None:
        material = item("vscode", "Visual Studio Code editor.", [])
        resource, score = best_match([AI_RESOURCE, EXAM_RESOURCE], material)
        self.assertIsNone(resource)
        self.assertEqual(score, 0.0)

    def test_empty_resources(self) -> None:
        resource, score = best_match([], item("anything"))
        self.assertIsNone(resource)
        self.assertEqual(score, 0.0)


if __name__ == "__main__":
    unittest.main()
