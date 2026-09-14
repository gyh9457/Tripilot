import logging

from src.domain.interfaces.email import EmailSender

logger = logging.getLogger(__name__)


class ConsoleEmailSender:
    """开发期邮件实现：重置链接打印到日志，便于本地端到端演示（零邮件基础设施）。"""

    def send_reset_link(self, email: str, link: str) -> None:
        logger.info("Password reset link for %s: %s", email, link)
