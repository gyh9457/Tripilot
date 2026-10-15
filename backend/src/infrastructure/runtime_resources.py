"""Process-owned business Redis and model HTTP pools, closed by API/Worker lifecycle."""
import httpx
import redis.asyncio as redis
from openai import AsyncOpenAI

from src.infrastructure.config import settings

_redis = None
_model_client = None
_subscription_redis = None


def get_business_redis(*, worker=False):
    global _redis
    if _redis is None:
        _redis = redis.from_url(settings.redis_url, decode_responses=True,
            max_connections=settings.redis_worker_pool_size if worker else max(1, settings.redis_pool_size // 2),
            socket_connect_timeout=settings.redis_socket_timeout_seconds,
            socket_timeout=settings.redis_socket_timeout_seconds)
    return _redis



def subscription_pubsub(connection):
    """A separate process-owned subscription pool has no ordinary command read timeout."""
    global _subscription_redis
    if connection is not _redis:
        return connection.pubsub()
    if _subscription_redis is None:
        _subscription_redis = redis.from_url(settings.redis_url, decode_responses=True,
            max_connections=max(1, settings.redis_pool_size - settings.redis_pool_size // 2),
            socket_connect_timeout=settings.redis_socket_timeout_seconds, socket_timeout=None)
    return _subscription_redis.pubsub()

def get_model_client():
    global _model_client
    if _model_client is None:
        _model_client = AsyncOpenAI(api_key=settings.llm_api_key or "unconfigured", base_url=settings.llm_base_url or None,
            max_retries=0, timeout=settings.model_timeout_seconds,
            http_client=httpx.AsyncClient(limits=httpx.Limits(max_connections=settings.planning_model_limit,
                max_keepalive_connections=settings.planning_model_limit)))
    return _model_client


async def close_resources():
    global _redis, _model_client, _subscription_redis
    if _model_client is not None:
        await _model_client.close()
        _model_client = None
    if _subscription_redis is not None:
        await _subscription_redis.aclose()
        _subscription_redis = None
    if _redis is not None:
        await _redis.aclose()
        _redis = None
