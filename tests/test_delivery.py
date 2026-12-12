"""投放回执与单篇重投。外部渠道由 HTTP 响应样本替代。"""

import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import httpx

from quark_promo import runner
from quark_promo.config import Settings
from quark_promo.models import PublishResult
from quark_promo.publishers.webhook import WebhookPublisher
from quark_promo.publishers.wechat_mp import WeChatMPPublisher
from scripts import check_delivery
from scripts.check_delivery import check_wechat


class DeliveryTest(unittest.TestCase):
    def webhook(self, response):
        url = "https://example.org/hook/private-token?key=secret"
        settings = Settings({"channels": {"webhook": {"urls": [url, url]}}})
        response.request = httpx.Request("POST", url)
        with patch.object(httpx, "Client") as client:
            post = client.return_value.__enter__.return_value.post
            post.return_value = response
            result = WebhookPublisher().publish(draft={}, resource=None, settings=settings)
        post.assert_called_once()
        self.assertNotIn("secret", repr(result))
        self.assertNotIn("private-token", repr(result))
        return result.status

    def test_webhook_rejections(self):
        for payload in ({"errcode": 40001}, {"code": 19021}, {"ok": False},
                        {"success": False}, {"StatusCode": 1}):
            with self.subTest(payload=payload):
                self.assertEqual(self.webhook(httpx.Response(200, json=payload)), "failed")
        self.assertEqual(self.webhook(httpx.Response(403, text="secret")), "failed")

    def test_webhook_accepts_generic_and_robot_receipts(self):
        for response in (httpx.Response(204), httpx.Response(200, text="ok"),
                         httpx.Response(200, json={"code": 200}),
                         httpx.Response(200, json={"errcode": 0})):
            self.assertEqual(self.webhook(response), "success")

    def test_wechat_needs_http_success_and_draft_id(self):
        settings = Settings({"channels": {"wechat_mp": {"appid": "app", "secret": "key"}}})
        for status, data, expected in [(500, {"media_id": "x"}, "failed"), (200, {}, "failed"),
                                       (200, {"media_id": "draft"}, "success")]:
            publisher = WeChatMPPublisher()
            with patch.object(publisher, "_access_token", return_value="token"), \
                 patch.object(publisher, "_upload_card", return_value="cover"), \
                 patch.object(httpx, "Client") as client:
                client.return_value.__enter__.return_value.post.return_value = httpx.Response(status, json=data)
                result = publisher.publish(draft={}, resource=None, settings=settings)
            self.assertEqual(result.status, expected)

    def test_wechat_uses_permanent_cover_and_posts_one_draft(self):
        settings = Settings({"channels": {"wechat_mp": {"appid": "app", "secret": "key"}}})
        draft = {"title": "测试", "body": "https://pan.quark.cn/s/demo", "image_path": __file__}
        with patch.object(httpx, "Client") as factory, patch.object(Path, "read_bytes", return_value=b"png"):
            client = factory.return_value.__enter__.return_value
            client.get.return_value = httpx.Response(200, json={"access_token": "token"})
            client.post.side_effect = [httpx.Response(200, json={"media_id": key}) for key in ("cover", "draft")]
            result = WeChatMPPublisher().publish(draft=draft, resource=None, settings=settings)
        upload, create = client.post.call_args_list
        self.assertTrue(upload.args[0].endswith("/material/add_material"))
        self.assertTrue(create.args[0].endswith("/draft/add"))
        article, = create.kwargs["json"]["articles"]
        self.assertEqual(article["thumb_media_id"], "cover")
        self.assertIn(draft["body"], article["content"])
        self.assertEqual(result.target, "draft:draft")

    def test_republish_filters_by_platform_and_enabled_switch(self):
        settings = Settings({"channels": {name: {"enabled": True}
                                          for name in ("export", "local_site", "wechat_mp")}})
        with patch.object(runner.repo, "get_draft", return_value={"platform": "zhihu"}), \
             patch.object(runner.repo, "add_publish"), \
             patch.object(runner.get_publisher("export"), "publish", return_value=PublishResult("manual")) as export, \
             patch.object(runner.get_publisher("webhook"), "publish") as webhook:
            results = runner.republish(1, [], settings)
            self.assertEqual([(r["channel"], r["status"]) for r in results], [("export", "manual")])
            export.assert_called_once()
            results = runner.republish(1, ["webhook"], settings)
            self.assertEqual(results[0]["status"], "failed")
            webhook.assert_not_called()
            self.assertEqual(runner.republish(1, [], Settings({}))[0]["status"], "failed")

    def test_check_wechat_reads_created_draft_without_resending(self):
        settings = Settings({"channels": {"wechat_mp": {"appid": "app", "secret": "key"}}})
        resource = {"share_url": "https://pan.quark.cn/s/demo", "share_code": "1234"}
        draft = {"title": "测试", "body": "https://pan.quark.cn/s/demo\n提取码：1234"}
        article = {"title": draft["title"], "content": draft["body"]}
        for data in ({"news_item": [article]}, {"news_item": []}, {"errcode": 40001},
                     {"news_item": [dict(article, content=resource["share_url"])]}):
            with self.subTest(data=data), patch.object(httpx, "Client") as factory, \
                 patch.object(WeChatMPPublisher, "_upload_card", return_value="cover"), \
                 patch("builtins.print"):
                client = factory.return_value.__enter__.return_value
                client.get.return_value = httpx.Response(200, json={"access_token": "token"})
                client.post.side_effect = [httpx.Response(200, json={"media_id": "new-draft"}),
                                           httpx.Response(200, json=data)]
                if data.get("news_item") == [article]:
                    check_wechat(resource, draft, settings)
                else:
                    with self.assertRaises(SystemExit):
                        check_wechat(resource, draft, settings)
                create, read = client.post.call_args_list
                self.assertTrue(create.args[0].endswith("/draft/add"))
                self.assertTrue(read.args[0].endswith("/draft/get"))
                self.assertEqual(read.kwargs["json"], {"media_id": "new-draft"})
                client.get.assert_called_once()


class BatchTest(unittest.TestCase):
    def setUp(self):
        self.target = datetime.now(timezone.utc) + timedelta(minutes=3)
        self.settings = Settings({"channels": {"wechat_mp": {"enabled": True, "appid": "test"}}})
        self.resource = {"id": 1, "active": 1, "title": "示例资源"}

    def test_waits_once_and_continues_without_retry_after_error(self):
        with patch.object(Settings, "load", return_value=self.settings), \
             patch.object(check_delivery, "wait_until") as wait, \
             patch.object(runner.repo, "get_resource", side_effect=lambda rid: dict(self.resource, id=rid)), \
             patch.object(check_delivery, "build_draft", return_value={}), \
             patch.object(check_delivery, "check_wechat", side_effect=[SystemExit("回读失败"), None]) as send, \
             patch("builtins.print"):
            status = check_delivery.run_batch([1, 3, 1], True, self.target)
        wait.assert_called_once_with(self.target)
        self.assertEqual(status, 1)
        self.assertEqual([call.args[0]["id"] for call in send.call_args_list], [1, 3])
        self.assertIs(send.call_args_list[0].args[3], send.call_args_list[1].args[3])

    def test_skips_resource_changed_during_wait(self):
        with patch.object(Settings, "load", return_value=self.settings), \
             patch.object(check_delivery, "wait_until"), \
             patch.object(runner.repo, "get_resource", side_effect=[self.resource, dict(self.resource, title="其他")]), \
             patch.object(check_delivery, "check_wechat") as send, patch("builtins.print"):
            self.assertEqual(check_delivery.run_batch([1], True, self.target), 1)
        send.assert_not_called()

    def test_account_change_or_disable_cancels_delivery(self):
        for channel in ({"enabled": False}, {"enabled": True, "appid": "other"}):
            updated = Settings({"channels": {"wechat_mp": channel}})
            with patch.object(Settings, "load", side_effect=[self.settings, updated]), \
                 patch.object(check_delivery, "wait_until"), \
                 patch.object(runner.repo, "get_resource", return_value=self.resource), \
                 patch.object(check_delivery, "check_wechat") as send, patch("builtins.print"):
                with self.assertRaises(SystemExit):
                    check_delivery.run_batch([1], True, self.target)
                send.assert_not_called()

    def test_missed_run_is_not_replayed(self):
        with self.assertRaises(SystemExit):
            check_delivery.wait_until(datetime.now(timezone.utc) - timedelta(minutes=2))

    def test_timer_rechecks_clock_and_starts_at_target(self):
        with patch.object(check_delivery, "datetime") as clock, \
             patch.object(check_delivery.time, "sleep") as sleep:
            clock.now.side_effect = [self.target - timedelta(seconds=12),
                                     self.target - timedelta(seconds=2), self.target]
            check_delivery.wait_until(self.target)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [10, 2])

    def test_cli_parses_beijing_time_and_two_ids(self):
        args = ["check_delivery.py", "--resource-id", "1", "3", "--at", "2026-12-12T22:00", "--wechat-draft"]
        with patch("sys.argv", args), patch.object(check_delivery, "run_batch", return_value=0) as batch:
            with self.assertRaises(SystemExit) as done:
                check_delivery.main()
        self.assertEqual(done.exception.code, 0)
        batch.assert_called_once_with([1, 3], True, datetime(2026, 12, 12, 14, tzinfo=timezone.utc))


if __name__ == "__main__":
    unittest.main()
