from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import UUID, uuid4


def _utc_now() -> datetime:
    # datetime.utcnow() 已弃用；保持 naive（与 DB 列一致），仅替换实现
    return datetime.now(timezone.utc).replace(tzinfo=None)


@dataclass
class User:
    email: str
    hashed_password: str
    display_name: str | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=_utc_now)
    # 会话吊销计数：重置密码或主动吊销时自增，使旧 access/refresh 令牌失效。
    token_version: int = 0
    is_active: bool = True
