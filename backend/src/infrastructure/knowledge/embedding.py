"""Bounded, validated embedding requests sharing online model admission and quota."""
import asyncio
import logging
from math import isfinite

from litellm import aembedding

from src.application.model_actor import current_model_actor
from src.infrastructure.config import settings
from src.infrastructure.external_capacity import external_permit
from src.infrastructure.model_quota import get_model_quota

logger = logging.getLogger(__name__)


def validate_vectors(vectors, count: int, dimensions: int) -> list[list[float]]:
    if len(vectors) != count:
        raise ValueError('Embedding response count mismatch')
    result = []
    for vector in vectors:
        if len(vector) != dimensions or any(
            isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v)
            for v in vector
        ) or not any(vector):
            raise ValueError('Invalid embedding dimensions or values')
        result.append([float(v) for v in vector])
    return result


class EmbeddingClient:
    def __init__(self, *, offline: bool = False):
        self.offline = offline
        self.model = settings.embedding_model
        self.dimensions = settings.embedding_dimensions
        self._semaphore = asyncio.Semaphore(1)
        self.request_count = 0
        self.last_total_tokens = None

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts or len(texts) > settings.embedding_batch_size:
            raise ValueError('Embedding batch size out of bounds')
        if any(not text.strip() or len(text) > 12000 for text in texts):
            raise ValueError('Embedding text length out of bounds')
        if not settings.embedding_api_key or not settings.embedding_base_url:
            raise RuntimeError('Embedding provider is not configured')
        async with self._semaphore:
            if self.offline:
                return await self._request(texts)
            async with external_permit('model'):
                await get_model_quota().consume(current_model_actor())
                return await self._request(texts)

    async def _request(self, texts):
        # No automatic retries: every actual online request consumes one existing model quota.
        async with asyncio.timeout(settings.embedding_timeout_seconds):
            self.request_count += 1
            self.last_total_tokens = None
            response = await aembedding(
                model=f'{settings.embedding_provider}/{self.model}',
                api_base=settings.embedding_base_url, api_key=settings.embedding_api_key,
                input=texts, dimensions=self.dimensions, timeout=settings.embedding_timeout_seconds,
                # Compatible endpoints can support dimensions on non-OpenAI model names.
                allowed_openai_params=['dimensions'],
                num_retries=0,
            )
        if response.model and response.model.removeprefix(f'{settings.embedding_provider}/') != self.model:
            raise ValueError('Embedding response model mismatch')
        ordered = sorted(response.data, key=lambda item: item['index'])
        if [item['index'] for item in ordered] != list(range(len(texts))):
            raise ValueError('Embedding response indices mismatch')
        vectors = validate_vectors([item['embedding'] for item in ordered], len(texts), self.dimensions)
        usage = response.usage
        tokens = getattr(usage, 'total_tokens', None)
        self.last_total_tokens = tokens if type(tokens) is int and tokens >= 0 else None
        logger.info('knowledge_embedding_usage', extra={
            'usage_scope': 'admin_import' if self.offline else 'online_query',
            'embedding_model': self.model, 'embedding_dimensions': self.dimensions,
            'embedding_tokens': getattr(usage, 'total_tokens', None), 'embedding_inputs': len(texts),
        })
        return vectors
