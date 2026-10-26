"""Chinese keyword + exact pgvector cosine retrieval with shared scope filters."""
import asyncio
import hashlib
import json
import logging
from datetime import date, datetime
from pathlib import Path
from typing import Any, cast
from zoneinfo import ZoneInfo

import jieba
from litellm.exceptions import APIError
from sqlalchemy import func, or_, select
from sqlmodel import col

from src.infrastructure.config import settings
from src.infrastructure.knowledge.embedding import EmbeddingClient, validate_vectors
from src.infrastructure.knowledge.models import KnowledgeChunk, KnowledgeDocument
from src.infrastructure.persistence.database import bounded_session, get_session_factory

logger = logging.getLogger(__name__)
ALIASES = {
    'xiamen_botanical_garden': ('厦门园林植物园', '厦门植物园', '园林植物园', '植物园', '万石植物园'),
    'xiamen_museum_main': ('厦门市博物馆主馆', '厦门市博物馆', '市博物馆主馆'),
    'shuzhuang_garden': ('菽庄花园',),
    'hulishan_fort': ('胡里山炮台', '胡里山炮台景区'),
}


def validated_citation_scopes(source_id, attraction_id, facts, excerpt, *, url, publisher):
    """Only versioned, explicitly named source facts can authorize restricted citations."""
    scopes = facts.get('citation_scopes', [])
    if 'citation_scopes' not in facts:
        return []
    if (source_id not in {'shuzhuang-guide', 'hulishan-study-route'}
            or not isinstance(scopes, list) or not scopes):
        raise ValueError('Invalid citation scope metadata')
    root = Path(__file__).resolve().parents[3] / 'knowledge' / 'xiamen' / 'sources'
    audited = json.loads((root / f'{source_id}.json').read_text())
    if (attraction_id != audited['place_id'] or url != audited['url']
            or publisher != audited['publisher']):
        raise ValueError('Citation scope source provenance does not match')
    if scopes != audited['facts'].get('citation_scopes'):
        raise ValueError('Citation scopes differ from the versioned source metadata')
    for scope in scopes:
        if (not isinstance(scope, dict)
                or scope not in audited['facts'].get('citation_scopes', [])
                or scope.get('purpose') not in {'historical_route', 'geographic_relation'}
                or not scope.get('target_name')
                or scope['target_name'] not in audited['text']
                or scope['target_name'] not in excerpt):
            raise ValueError('Unregistered citation scope or target absent from source body')
    return scopes


def resolve_attraction(name: str) -> str | None:
    return next((key for key, values in ALIASES.items() if name.strip() in (*values, key)), None)


def resolve_places(destination: str, names: list[str]) -> list[str]:
    if destination.strip().lower() not in ('厦门', '厦门市', 'xiamen'):
        return []
    return sorted({place for name in names if (place := resolve_attraction(name))})


def tokenize(text: str) -> list[str]:
    return sorted({token.strip() for token in jieba.cut(text) if token.strip() and token.isalnum()})


def applicable(start: date | None, end: date | None, visit_date: date | None) -> bool:
    day = visit_date or datetime.now(ZoneInfo('Asia/Shanghai')).date()
    return (start is None or start <= day) and (end is None or end >= day)


def reciprocal_rank_fusion(keyword: list[str], vector: list[str], *, k: int = 60) -> list[str]:
    scores = {}
    for ranking in (keyword, vector):
        for rank, identifier in enumerate(dict.fromkeys(ranking), 1):
            scores[identifier] = scores.get(identifier, 0) + 1 / (k + rank)
    return sorted(scores, key=lambda identifier: (-scores[identifier], identifier))


class PgKnowledgeRetriever:
    def __init__(self, session_factory, embedding_client, *, index_version=None,
                 model=None, dimensions=None, top_k=5, candidates=20):
        self.session_factory = session_factory
        self.embedding_client = embedding_client
        self.index_version = index_version or settings.embedding_index_version
        self.model = model or settings.embedding_model
        self.dimensions = dimensions or settings.embedding_dimensions
        self.top_k = top_k
        self.candidates = candidates
        self._query_vectors = {}
        self._embedding_requests = 0
        self.last_retrieval_stats = {}
        self._embedding_lock = asyncio.Lock()

    async def describe_index(self) -> dict:
        """Fingerprint actual completed DB versions without reading vectors or calling providers."""
        statement = select(KnowledgeDocument).where(
            col(KnowledgeDocument.city) == '厦门', col(KnowledgeDocument.active).is_(True),
            col(KnowledgeDocument.index_version) == self.index_version,
            col(KnowledgeDocument.model) == self.model,
            col(KnowledgeDocument.dimensions) == self.dimensions,
        ).order_by(col(KnowledgeDocument.source_id), col(KnowledgeDocument.version))
        async with bounded_session(self.session_factory) as session:
            documents = (await session.execute(statement)).scalars().all()
            entries = [{key: getattr(doc, key) for key in (
                'source_id', 'attraction_id', 'version', 'valid_from', 'valid_until',
                'retrieval_from', 'superseded_from')} for doc in documents]
        digest = hashlib.sha256(json.dumps(entries, sort_keys=True, default=str).encode()).hexdigest()
        return {'status': 'captured', 'digest': digest, 'document_count': len(entries)}

    async def query_vector(self, query: str) -> list[float]:
        # Instance lifetime is one planning operation; failures and cancellations are not cached.
        async with self._embedding_lock:
            if query not in self._query_vectors:
                self._embedding_requests += 1
                vector = validate_vectors(await self.embedding_client.embed([query]), 1, self.dimensions)[0]
                if len(self._query_vectors) >= 64:
                    self._query_vectors.pop(next(iter(self._query_vectors)))
                self._query_vectors[query] = vector
            return self._query_vectors[query]

    async def retrieve(self, destination: str, names: list[str], query: str,
                       visit_date: date | None = None, *, strategy: str = 'hybrid') -> list[dict]:
        if strategy not in ('keyword', 'vector', 'hybrid'):
            raise ValueError('Unknown retrieval strategy')
        request_start = self._embedding_requests
        provider_start = getattr(self.embedding_client, 'request_count', None)
        stats = {
            'strategy': strategy, 'retrieval_mode': strategy,
            'embedding_requests': 0, 'cache_hit': False,
            'provider_requests': 0,
            'provider_tokens': 0, 'provider_cost': 0,
            'keyword_candidates': 0, 'vector_candidates': 0,
        }
        self.last_retrieval_stats = stats
        places = resolve_places(destination, names)
        if not places:
            return []
        day = visit_date or datetime.now(ZoneInfo('Asia/Shanghai')).date()
        filters = (
            col(KnowledgeDocument.city) == '厦门', col(KnowledgeDocument.attraction_id).in_(places),
            col(KnowledgeDocument.active).is_(True),
            col(KnowledgeDocument.index_version) == self.index_version,
            col(KnowledgeDocument.model) == self.model, col(KnowledgeDocument.dimensions) == self.dimensions,
            or_(col(KnowledgeDocument.retrieval_from).is_(None), col(KnowledgeDocument.retrieval_from) <= day),
            or_(col(KnowledgeDocument.superseded_from).is_(None), col(KnowledgeDocument.superseded_from) > day),
            or_(col(KnowledgeDocument.valid_from).is_(None), col(KnowledgeDocument.valid_from) <= day),
            or_(col(KnowledgeDocument.valid_until).is_(None), col(KnowledgeDocument.valid_until) >= day),
        )
        base = select(KnowledgeChunk, KnowledgeDocument).join(
            KnowledgeDocument, col(KnowledgeChunk.document_id) == col(KnowledgeDocument.id),
        ).where(*filters)
        terms = tokenize(query + ' ' + ' '.join(names))[:64]
        keyword_rows = []
        vector_rows = []
        if strategy != 'vector' and terms:
            async with bounded_session(self.session_factory) as session:
                # Explicit jieba-0.42/simple tokenizer; never default English stemming.
                tsv = func.to_tsvector('simple', col(KnowledgeChunk.keywords))
                tsq = func.to_tsquery('simple', ' | '.join(terms))
                keyword_rows = list((await session.execute(base.where(tsv.op('@@')(tsq)).order_by(
                    func.ts_rank_cd(tsv, tsq).desc(), col(KnowledgeChunk.id),
                ).limit(self.candidates))).all())
        mode = strategy
        if strategy != 'keyword':
            stats['cache_hit'] = query in self._query_vectors
            try:
                vector = await self.query_vector(query)
            except (RuntimeError, ValueError, TimeoutError, APIError):
                mode = 'keyword_fallback' if strategy == 'hybrid' else 'vector_unavailable'
                logger.warning('knowledge_embedding_unavailable', exc_info=False)
            else:
                async with bounded_session(self.session_factory) as session:
                    vector_rows = list((await session.execute(base.order_by(
                        cast(Any, col(KnowledgeChunk.embedding)).cosine_distance(vector), col(KnowledgeChunk.id),
                    ).limit(self.candidates))).all())
            finally:
                stats['embedding_requests'] = self._embedding_requests - request_start
                if provider_start is not None:
                    stats['provider_requests'] = self.embedding_client.request_count - provider_start
                    stats['provider_tokens'] = (self.embedding_client.last_total_tokens
                                                if stats['provider_requests'] else 0)
                    stats['provider_cost'] = None if stats['provider_requests'] else 0
                elif stats['embedding_requests']:
                    stats.update(provider_requests=None, provider_tokens=None, provider_cost=None)
        stats.update(retrieval_mode=mode, keyword_candidates=len(keyword_rows),
                     vector_candidates=len(vector_rows))
        rows = {chunk.id: (chunk, doc) for chunk, doc in [*keyword_rows, *vector_rows]}
        ranking = reciprocal_rank_fusion(
            [chunk.id for chunk, _ in keyword_rows], [chunk.id for chunk, _ in vector_rows],
        )[:self.top_k]
        logger.info('knowledge_retrieval', extra={
            'retrieval_mode': mode, 'keyword_candidates': len(keyword_rows),
            'vector_candidates': len(vector_rows), 'rrf_k': 60, 'top_k': self.top_k,
        })
        evidence = []
        for identifier in ranking:
            chunk, doc = rows[identifier]
            evidence.append({
                'citation_id': chunk.id, 'source_id': doc.source_id, 'attraction_id': doc.attraction_id,
                'title': doc.title, 'publisher': doc.publisher, 'url': doc.url,
                'version': doc.version, 'paragraph_id': chunk.paragraph_id,
                'excerpt': chunk.excerpt, 'fetched_at': doc.fetched_at.isoformat(),
                'official_updated_at': doc.official_updated_at.isoformat() if doc.official_updated_at else None,
                'valid_from': doc.valid_from.isoformat() if doc.valid_from else None,
                'valid_until': doc.valid_until.isoformat() if doc.valid_until else None,
                'retrieval_mode': mode, 'facts': doc.facts,
                'temporal_status': 'dated' if doc.official_updated_at else 'official_date_unknown',
            })
        return evidence


def get_knowledge_retriever():
    if not settings.knowledge_enabled:
        return None
    return PgKnowledgeRetriever(get_session_factory(), EmbeddingClient())
