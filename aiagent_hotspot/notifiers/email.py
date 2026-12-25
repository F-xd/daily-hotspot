"""SMTP 邮件推送（支持 SSL / STARTTLS / 明文）。"""

from __future__ import annotations

import asyncio
import smtplib
import ssl
from email.message import EmailMessage

from ..errors import NotificationError
from ..models import DailyReport
from ..render import email_subject, render_email_html, render_plain_text


class EmailNotifier:
    name = "email"

    def __init__(
        self,
        *,
        host: str,
        port: int,
        sender: str,
        recipients: tuple[str, ...],
        username: str | None = None,
        password: str | None = None,
        security: str = "ssl",
        timeout: float = 20.0,
    ) -> None:
        self._host = host
        self._port = port
        self._sender = sender
        self._recipients = recipients
        self._username = username
        self._password = password
        self._security = security
        self._timeout = timeout

    async def send(self, report: DailyReport) -> None:
        if not self._recipients:
            raise NotificationError("邮件收件人列表为空")
        message = EmailMessage()
        message["Subject"] = email_subject(report)
        message["From"] = self._sender
        message["To"] = ", ".join(self._recipients)
        message.set_content(render_plain_text(report))
        message.add_alternative(render_email_html(report), subtype="html")
        try:
            await asyncio.to_thread(self._send_sync, message)
        except NotificationError:
            raise
        except (smtplib.SMTPException, OSError) as exc:
            raise NotificationError(f"邮件发送失败：{exc}") from exc

    def _send_sync(self, message: EmailMessage) -> None:
        context = ssl.create_default_context()
        if self._security == "ssl":
            client: smtplib.SMTP = smtplib.SMTP_SSL(
                self._host,
                self._port,
                timeout=self._timeout,
                context=context,
            )
        else:
            client = smtplib.SMTP(
                self._host, self._port, timeout=self._timeout
            )
        try:
            if self._security == "starttls":
                client.ehlo()
                client.starttls(context=context)
                client.ehlo()
            if self._username:
                client.login(self._username, self._password or "")
            client.send_message(message)
        finally:
            try:
                client.quit()
            except (smtplib.SMTPException, OSError):
                pass
