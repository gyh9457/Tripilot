from typing import Protocol


class EmailSender(Protocol):
    """邮件发送端口。开发期由 ConsoleEmailSender 经日志投递；生产可换 SmtpEmailSender。"""

    def send_reset_link(self, email: str, link: str) -> None: ...
