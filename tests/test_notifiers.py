from __future__ import annotations

import base64
import hashlib
import hmac
import json
import smtplib
import ssl
import unittest
from dataclasses import replace
from email.message import EmailMessage
from unittest.mock import patch

import httpx

from aiagent_hotspot.config import Config
from aiagent_hotspot.errors import ConfigError, NotificationError
from aiagent_hotspot.models import DailyReport
from aiagent_hotspot.notifiers import build_notifiers, push_report
from aiagent_hotspot.notifiers.dingtalk import DingTalkNotifier, dingtalk_sign
from aiagent_hotspot.notifiers.email import EmailNotifier
from aiagent_hotspot.notifiers.feishu import FeishuNotifier, feishu_sign
from aiagent_hotspot.notifiers.telegram import TelegramNotifier
from aiagent_hotspot.notifiers.wecom import WeComNotifier
from tests.factories import make_report, with_items


class FakeOkNotifier:
    name = "ok"

    async def send(self, report: DailyReport) -> None:
        return None


class FakeFailNotifier:
    name = "fail"

    async def send(self, report: DailyReport) -> None:
        raise NotificationError("boom")


class NotifierTestCase(unittest.IsolatedAsyncioTestCase):
    async def make_http(self, handler) -> httpx.AsyncClient:
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self.addAsyncCleanup(client.aclose)
        return client

    # ------------------------------------------------------------- 企业微信
    async def test_wecom_sends_markdown_and_splits_long_report(self) -> None:
        payloads: list[dict] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.host, "qyapi.weixin.qq.com")
            payloads.append(json.loads(request.content))
            return httpx.Response(200, json={"errcode": 0, "errmsg": "ok"})

        report = make_report()
        items = tuple(
            replace(
                report.items[0],
                rank=index,
                code=f"{index:06d}",
                name=f"测试股票{index}",
            )
            for index in range(1, 16)
        )
        big_report = with_items(report, items)
        client = await self.make_http(handler)
        await WeComNotifier("https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=x", client).send(big_report)

        self.assertGreaterEqual(len(payloads), 2)
        for payload in payloads:
            self.assertEqual(payload["msgtype"], "markdown")
            self.assertLessEqual(len(payload["markdown"]["content"].encode("utf-8")), 4096)
        combined = "\n".join(payload["markdown"]["content"] for payload in payloads)
        self.assertIn("测试股票1", combined)
        self.assertIn("测试股票15", combined)

    async def test_wecom_error_response_raises(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"errcode": 93000, "errmsg": "invalid webhook url"})

        client = await self.make_http(handler)
        with self.assertRaises(NotificationError) as ctx:
            await WeComNotifier("https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=x", client).send(make_report())
        self.assertIn("93000", str(ctx.exception))

    # ----------------------------------------------------------------- 飞书
    async def test_feishu_card_and_signature(self) -> None:
        payloads: list[dict] = []
        secret = "feishu-secret"

        async def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.host, "open.feishu.cn")
            payloads.append(json.loads(request.content))
            return httpx.Response(200, json={"code": 0, "msg": "success"})

        client = await self.make_http(handler)
        await FeishuNotifier(
            "https://open.feishu.cn/open-apis/bot/v2/hook/x", client, secret=secret
        ).send(make_report())

        self.assertEqual(len(payloads), 1)
        payload = payloads[0]
        self.assertEqual(payload["msg_type"], "interactive")
        self.assertIn("AI Agent 热度榜", payload["card"]["header"]["title"]["content"])
        content = payload["card"]["elements"][0]["content"]
        self.assertIn("天融信", content)
        self.assertIn("顶点软件", content)
        timestamp = payload["timestamp"]
        string_to_sign = f"{timestamp}\n{secret}"
        expected = base64.b64encode(
            hmac.new(string_to_sign.encode("utf-8"), digestmod=hashlib.sha256).digest()
        ).decode("utf-8")
        self.assertEqual(payload["sign"], expected)
        self.assertEqual(payload["sign"], feishu_sign(timestamp, secret))

    async def test_feishu_without_secret_has_no_signature(self) -> None:
        payloads: list[dict] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            payloads.append(json.loads(request.content))
            return httpx.Response(200, json={"StatusCode": 0, "StatusMessage": "success"})

        client = await self.make_http(handler)
        await FeishuNotifier("https://open.feishu.cn/open-apis/bot/v2/hook/x", client).send(make_report())
        self.assertNotIn("sign", payloads[0])
        self.assertNotIn("timestamp", payloads[0])

    async def test_feishu_error_raises(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"code": 19021, "msg": "sign match fail"})

        client = await self.make_http(handler)
        with self.assertRaises(NotificationError) as ctx:
            await FeishuNotifier(
                "https://open.feishu.cn/open-apis/bot/v2/hook/x", client, secret="bad"
            ).send(make_report())
        self.assertIn("19021", str(ctx.exception))

    # ----------------------------------------------------------------- 钉钉
    async def test_dingtalk_signature_and_payload(self) -> None:
        requests_seen: list[tuple[httpx.Request, dict]] = []
        secret = "ding-secret"

        async def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.host, "oapi.dingtalk.com")
            self.assertEqual(request.url.params["access_token"], "abc")
            requests_seen.append((request, json.loads(request.content)))
            return httpx.Response(200, json={"errcode": 0, "errmsg": "ok"})

        client = await self.make_http(handler)
        await DingTalkNotifier(
            "https://oapi.dingtalk.com/robot/send?access_token=abc",
            client,
            secret=secret,
        ).send(make_report())

        self.assertEqual(len(requests_seen), 1)
        request, payload = requests_seen[0]
        timestamp = request.url.params["timestamp"]
        self.assertTrue(timestamp.isdigit() and len(timestamp) == 13)
        self.assertEqual(request.url.params["sign"], dingtalk_sign(timestamp, secret))
        self.assertEqual(payload["msgtype"], "markdown")
        self.assertIn("天融信", payload["markdown"]["text"])
        self.assertIn("AI Agent 热度榜", payload["markdown"]["title"])

    async def test_dingtalk_error_raises(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"errcode": 310000, "errmsg": "sign not match"})

        client = await self.make_http(handler)
        with self.assertRaises(NotificationError) as ctx:
            await DingTalkNotifier(
                "https://oapi.dingtalk.com/robot/send?access_token=abc",
                client,
                secret="bad",
            ).send(make_report())
        self.assertIn("310000", str(ctx.exception))

    # ------------------------------------------------------------- Telegram
    async def test_telegram_sends_html(self) -> None:
        payloads: list[dict] = []
        paths: list[str] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            paths.append(request.url.path)
            payloads.append(json.loads(request.content))
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

        client = await self.make_http(handler)
        await TelegramNotifier("123:ABC", "10001", client).send(make_report())

        self.assertEqual(paths, ["/bot123:ABC/sendMessage"])
        payload = payloads[0]
        self.assertEqual(payload["chat_id"], "10001")
        self.assertEqual(payload["parse_mode"], "HTML")
        self.assertTrue(payload["disable_web_page_preview"])
        self.assertIn("<b>1. 天融信（002212）｜热度 68.31</b>", payload["text"])
        self.assertIn('<a href="https://finance.eastmoney.com/a/202612253964382427.html"', payload["text"])

    async def test_telegram_error_raises(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                400, json={"ok": False, "description": "Bad Request: chat not found"}
            )

        client = await self.make_http(handler)
        with self.assertRaises(NotificationError) as ctx:
            await TelegramNotifier("123:ABC", "bad-chat", client).send(make_report())
        self.assertIn("chat not found", str(ctx.exception))

    # ----------------------------------------------------------------- 邮件
    async def test_email_ssl_sends_html_and_plain(self) -> None:
        with patch("aiagent_hotspot.notifiers.email.smtplib.SMTP_SSL") as smtp_cls:
            instance = smtp_cls.return_value
            notifier = EmailNotifier(
                host="smtp.example.com",
                port=465,
                sender="from@example.com",
                recipients=("a@example.com", "b@example.com"),
                username="from@example.com",
                password="secret",
                security="ssl",
            )
            await notifier.send(make_report())

            smtp_cls.assert_called_once()
            self.assertEqual(smtp_cls.call_args.args, ("smtp.example.com", 465))
            self.assertEqual(smtp_cls.call_args.kwargs["timeout"], 20.0)
            self.assertIsInstance(smtp_cls.call_args.kwargs["context"], ssl.SSLContext)
            instance.login.assert_called_once_with("from@example.com", "secret")
            instance.send_message.assert_called_once()
            instance.quit.assert_called_once()

            message = instance.send_message.call_args.args[0]
            self.assertIsInstance(message, EmailMessage)
            self.assertEqual(message["To"], "a@example.com, b@example.com")
            self.assertIn("AI Agent 热度榜", message["Subject"])
            self.assertIn("Top 2", message["Subject"])
            html_body = message.get_body(preferencelist=("html",)).get_content()
            plain_body = message.get_body(preferencelist=("plain",)).get_content()
            self.assertIn("<html", html_body)
            self.assertIn("天融信", html_body)
            self.assertIn("顶点软件", plain_body)
            self.assertFalse(instance.ehlo.called)

    async def test_email_starttls_without_login(self) -> None:
        with patch("aiagent_hotspot.notifiers.email.smtplib.SMTP") as smtp_cls:
            instance = smtp_cls.return_value
            notifier = EmailNotifier(
                host="smtp.example.com",
                port=587,
                sender="from@example.com",
                recipients=("a@example.com",),
                security="starttls",
            )
            await notifier.send(make_report())

            smtp_cls.assert_called_once()
            self.assertEqual(instance.ehlo.call_count, 2)
            instance.starttls.assert_called_once()
            self.assertIsInstance(
                instance.starttls.call_args.kwargs["context"], ssl.SSLContext
            )
            instance.login.assert_not_called()
            instance.send_message.assert_called_once()
            instance.quit.assert_called_once()

    async def test_email_failure_raises_and_quits(self) -> None:
        with patch("aiagent_hotspot.notifiers.email.smtplib.SMTP_SSL") as smtp_cls:
            instance = smtp_cls.return_value
            instance.send_message.side_effect = smtplib.SMTPException("smtp down")
            notifier = EmailNotifier(
                host="smtp.example.com",
                port=465,
                sender="from@example.com",
                recipients=("a@example.com",),
                security="ssl",
            )
            with self.assertRaises(NotificationError) as ctx:
                await notifier.send(make_report())
            self.assertIn("smtp down", str(ctx.exception))
            instance.quit.assert_called_once()


class PushReportTests(unittest.IsolatedAsyncioTestCase):
    async def test_push_report_collects_partial_failure(self) -> None:
        report = make_report()
        with self.assertLogs("aiagent_hotspot.notifiers", level="WARNING"):
            results = await push_report(
                report,
                Config(),
                notifiers=[FakeOkNotifier(), FakeFailNotifier()],
            )
        self.assertEqual([result.channel for result in results], ["ok", "fail"])
        self.assertTrue(results[0].ok)
        self.assertFalse(results[1].ok)
        self.assertIn("NotificationError: boom", results[1].detail)

    async def test_push_report_requires_channels(self) -> None:
        with self.assertRaises(ConfigError):
            await push_report(make_report(), Config())

    async def test_build_notifiers_all_channels(self) -> None:
        config = Config(
            push_channels=("wecom", "feishu", "dingtalk", "telegram", "email"),
            wecom_webhook="https://example.com/wecom",
            feishu_webhook="https://example.com/feishu",
            feishu_secret="fs",
            dingtalk_webhook="https://example.com/dingtalk",
            dingtalk_secret="dt",
            telegram_bot_token="token",
            telegram_chat_id="42",
            smtp_host="smtp.example.com",
            smtp_from="from@example.com",
            smtp_to=("to@example.com",),
            smtp_user="from@example.com",
            smtp_password="pwd",
        )

        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"errcode": 0, "code": 0, "ok": True})

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self.addAsyncCleanup(client.aclose)
        notifiers = build_notifiers(config, client)
        self.assertEqual(
            [notifier.name for notifier in notifiers],
            ["wecom", "feishu", "dingtalk", "telegram", "email"],
        )
        self.assertIsInstance(notifiers[0], WeComNotifier)
        self.assertIsInstance(notifiers[1], FeishuNotifier)
        self.assertIsInstance(notifiers[2], DingTalkNotifier)
        self.assertIsInstance(notifiers[3], TelegramNotifier)
        self.assertIsInstance(notifiers[4], EmailNotifier)


if __name__ == "__main__":
    unittest.main()
