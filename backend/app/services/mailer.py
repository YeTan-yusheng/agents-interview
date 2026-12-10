import asyncio
import logging
import smtplib
from email.message import EmailMessage
from email.utils import parseaddr

from app.core.config import settings

logger = logging.getLogger(__name__)


def _send_sync(to_email: str, subject: str, body: str) -> None:
    raw_from = settings.mail_from or settings.mail_username
    _, envelope_sender = parseaddr(raw_from)
    envelope_sender = envelope_sender or settings.mail_username

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = raw_from
    msg["To"] = to_email
    msg.set_content(body)

    if settings.mail_ssl_tls:
        with smtplib.SMTP_SSL(settings.mail_host, settings.mail_port, timeout=15) as server:
            if settings.mail_username:
                server.login(settings.mail_username, settings.mail_password)
            server.send_message(msg, from_addr=envelope_sender, to_addrs=[to_email])
    else:
        with smtplib.SMTP(settings.mail_host, settings.mail_port, timeout=15) as server:
            server.ehlo()
            server.starttls()
            if settings.mail_username:
                server.login(settings.mail_username, settings.mail_password)
            server.send_message(msg, from_addr=envelope_sender, to_addrs=[to_email])


async def send_verification_email(to_email: str, code: str, purpose: str) -> bool:
    """发送验证码邮件；未配置 SMTP 时返回 False（由上层按开发模式透传 dev_code）。"""
    if not settings.mail_host.strip():
        logger.info("未配置 SMTP，跳过发送邮件 purpose=%s to=%s", purpose, to_email)
        return False

    action = "邮箱验证" if purpose == "register" else "重置密码"
    subject = f"【{settings.app_name}】{action}验证码"
    body = (
        f"您好！\n\n"
        f"您正在进行{action}操作，验证码为：{code}\n"
        f"验证码将在 {settings.email_code_ttl_minutes} 分钟后过期，请勿泄露给他人。\n"
    )
    await asyncio.to_thread(_send_sync, to_email, subject, body)
    return True
