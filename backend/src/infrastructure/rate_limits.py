"""Shared Redis fixed windows, counted atomically with expiry."""

import asyncio
from hashlib import sha256

from redis.exceptions import RedisError

from src.domain.exceptions import RateLimitExceededError, RateLimitUnavailableError

# The first request opens a 60-second window. Every attempt counts in all scopes.
_WINDOW = """
local retry = 0
for i, key in ipairs(KEYS) do
    local count = redis.call('INCR', key)
    if count == 1 then redis.call('EXPIRE', key, 60) end
    local ttl = redis.call('TTL', key)
    if ttl < 0 then redis.call('EXPIRE', key, 60); ttl = 60 end
    if count > tonumber(ARGV[i]) then retry = math.max(retry, ttl, 1) end
end
return retry
"""


def rate_key(scope: str, identity: str) -> str:
    return "tripilot:rate:" + scope + ":" + sha256(identity.encode()).hexdigest()


class RedisRateLimiter:
    def __init__(self, redis):
        self.redis = redis

    async def check(self, limits: list[tuple[str, int]]) -> None:
        try:
            async with asyncio.timeout(2):
                retry = int(
                    await self.redis.eval(
                        _WINDOW,
                        len(limits),
                        *(key for key, _ in limits),
                        *(limit for _, limit in limits),
                    )
                )
        except RedisError, OSError, TimeoutError:
            raise RateLimitUnavailableError("服务暂不可用，请稍后重试") from None
        if retry:
            raise RateLimitExceededError("请求过于频繁，请稍后重试", max(1, retry))
