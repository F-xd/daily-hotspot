from __future__ import annotations

import unittest
from datetime import time

from aiagent_hotspot.config import Config
from aiagent_hotspot.errors import ConfigError
from aiagent_hotspot.models import Weights


class ConfigTests(unittest.TestCase):
    def test_defaults(self) -> None:
        config = Config.from_env(env={})
        self.assertEqual(config.board_code, "BK0809")
        self.assertEqual(config.board_name, "AI智能体")
        self.assertIn("AI智能体", config.board_aliases)
        self.assertIn("AI Agent", config.board_aliases)
        self.assertEqual(config.top_n, 10)
        self.assertEqual(
            config.weights,
            Weights(turnover=0.4, change_pct=0.3, net_inflow=0.2, news_mentions=0.1),
        )
        self.assertEqual(config.run_at, time(11, 0))
        self.assertEqual(config.push_channels, ())
        self.assertEqual(config.smtp_port, 465)
        self.assertEqual(config.smtp_security, "ssl")

    def test_blank_board_code_disables_code_and_keeps_aliases(self) -> None:
        config = Config.from_env(
            env={
                "CONCEPT_BOARD_CODE": "  ",
                "CONCEPT_BOARD_NAME": "智能体",
                "CONCEPT_BOARD_ALIASES": "AI Agent, AIAegnt, ",
            }
        )
        self.assertIsNone(config.board_code)
        self.assertEqual(config.board_aliases, ("智能体", "AI Agent", "AIAegnt"))

    def test_custom_weights_and_run_time(self) -> None:
        config = Config.from_env(
            env={
                "WEIGHT_TURNOVER": "0.5",
                "WEIGHT_CHANGE": "0.2",
                "WEIGHT_NET_INFLOW": "0.2",
                "WEIGHT_NEWS": "0.1",
                "RUN_AT": "09:35",
                "TOP_N": "5",
                "MAX_NEWS_LINKS": "3",
                "REPORT_DIR": "tmp/reports",
                "LOG_LEVEL": "debug",
            }
        )
        self.assertAlmostEqual(config.weights.turnover, 0.5)
        self.assertEqual(config.run_at, time(9, 35))
        self.assertEqual(config.top_n, 5)
        self.assertEqual(config.max_news_links, 3)
        self.assertEqual(str(config.report_dir).replace("\\", "/"), "tmp/reports")
        self.assertEqual(config.log_level, "DEBUG")

    def test_auto_detect_channels(self) -> None:
        config = Config.from_env(
            env={
                "WECOM_WEBHOOK": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=x",
                "FEISHU_WEBHOOK": "https://open.feishu.cn/open-apis/bot/v2/hook/x",
                "DINGTALK_WEBHOOK": "https://oapi.dingtalk.com/robot/send?access_token=x",
                "TELEGRAM_BOT_TOKEN": "token",
                "TELEGRAM_CHAT_ID": "10001",
                "SMTP_HOST": "smtp.example.com",
                "SMTP_USER": "sender@example.com",
                "SMTP_PASSWORD": "secret",
                "SMTP_TO": "a@example.com; b@example.com",
            }
        )
        self.assertEqual(
            config.push_channels, ("wecom", "feishu", "dingtalk", "telegram", "email")
        )
        self.assertEqual(config.smtp_from, "sender@example.com")
        self.assertEqual(config.smtp_to, ("a@example.com", "b@example.com"))

    def test_explicit_channels_subset(self) -> None:
        config = Config.from_env(
            env={
                "PUSH_CHANNELS": "wecom, telegram, wecom",
                "WECOM_WEBHOOK": "https://example.com/hook",
                "TELEGRAM_BOT_TOKEN": "token",
                "TELEGRAM_CHAT_ID": "42",
                "FEISHU_WEBHOOK": "https://example.com/feishu",
            }
        )
        self.assertEqual(config.push_channels, ("wecom", "telegram"))

    def test_explicit_channel_missing_credentials(self) -> None:
        cases = [
            ("feishu", "FEISHU_WEBHOOK"),
            ("dingtalk", "DINGTALK_WEBHOOK"),
            ("telegram", "TELEGRAM_BOT_TOKEN"),
            ("email", "SMTP_HOST"),
        ]
        for channel, expected_message in cases:
            with self.subTest(channel=channel):
                with self.assertRaises(ConfigError) as ctx:
                    Config.from_env(env={"PUSH_CHANNELS": channel})
                self.assertIn(expected_message, str(ctx.exception))

    def test_email_requires_recipients(self) -> None:
        with self.assertRaises(ConfigError) as ctx:
            Config.from_env(
                env={
                    "PUSH_CHANNELS": "email",
                    "SMTP_HOST": "smtp.example.com",
                    "SMTP_FROM": "from@example.com",
                }
            )
        self.assertIn("SMTP_TO", str(ctx.exception))

    def test_unknown_channel(self) -> None:
        with self.assertRaises(ConfigError):
            Config.from_env(env={"PUSH_CHANNELS": "wecom,slack"})

    def test_bad_weights(self) -> None:
        with self.assertRaises(ConfigError) as ctx:
            Config.from_env(env={"WEIGHT_TURNOVER": "0.5"})
        self.assertIn("和必须为 1.0", str(ctx.exception))
        with self.assertRaises(ConfigError):
            Config.from_env(
                env={
                    "WEIGHT_TURNOVER": "1.2",
                    "WEIGHT_CHANGE": "-0.2",
                    "WEIGHT_NET_INFLOW": "0",
                    "WEIGHT_NEWS": "0",
                }
            )

    def test_bad_run_at_and_top_n(self) -> None:
        for value in ("11", "25:00", "11:60", "ab:cd"):
            with self.subTest(run_at=value):
                with self.assertRaises(ConfigError):
                    Config.from_env(env={"RUN_AT": value})
        with self.assertRaises(ConfigError):
            Config.from_env(env={"TOP_N": "0"})
        with self.assertRaises(ConfigError):
            Config.from_env(env={"TOP_N": "abc"})

    def test_smtp_security_defaults(self) -> None:
        config = Config.from_env(env={"SMTP_SECURITY": "starttls"})
        self.assertEqual(config.smtp_port, 587)
        config = Config.from_env(env={"SMTP_SECURITY": "none"})
        self.assertEqual(config.smtp_port, 25)
        with self.assertRaises(ConfigError):
            Config.from_env(env={"SMTP_SECURITY": "tls"})

    def test_require_channels(self) -> None:
        with self.assertRaises(ConfigError):
            Config.from_env(env={}).require_channels()


if __name__ == "__main__":
    unittest.main()
