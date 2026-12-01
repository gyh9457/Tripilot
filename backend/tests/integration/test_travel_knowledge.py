"""Run with KNOWLEDGE_DATABASE_URL set to an isolated PostgreSQL + pgvector database."""
import json
import os
from datetime import date, datetime
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.infrastructure.config import settings
from src.infrastructure.knowledge.importer import import_source
from src.infrastructure.knowledge.models import KnowledgeChunk, KnowledgeDocument
from src.infrastructure.knowledge.retrieval import PgKnowledgeRetriever

pytestmark = pytest.mark.skipif(not os.getenv('KNOWLEDGE_DATABASE_URL'), reason='requires isolated pgvector database')


class FakeEmbedding:
    model = 'test-chinese'
    dimensions = 2

    async def embed(self, texts):
        return [[1.0, 0.0] if '轮椅' in content or '行动不便' in content else [0.0, 1.0] for content in texts]


def source(identifier, content, *, valid_until=None, place='xiamen_museum_main'):
    return {'source_id': identifier, 'place_id': place, 'title': '规则', 'publisher': '厦门市博物馆' if place == 'xiamen_museum_main' else '厦门市鼓浪屿文化旅游发展中心',
                'url': 'https://www.xmmuseum.com/' if place == 'xiamen_museum_main' else 'https://www.glyylq.cn/article.php?id=157', 'published_at': None,
                'retrieved_at': '2026-10-20T00:00:00+08:00', 'text': content,
                'reviewed': True, 'valid_until': valid_until}


@pytest.fixture
async def knowledge_db(monkeypatch):
    monkeypatch.setattr(settings, 'embedding_index_version', 'test-v1')
    engine = create_async_engine(os.environ['KNOWLEDGE_DATABASE_URL'])
    async with engine.begin() as connection:
        await connection.execute(text('CREATE EXTENSION IF NOT EXISTS vector'))
        await connection.run_sync(KnowledgeChunk.__table__.drop, checkfirst=True)
        await connection.run_sync(KnowledgeDocument.__table__.drop, checkfirst=True)
        await connection.run_sync(KnowledgeDocument.__table__.create)
        await connection.run_sync(KnowledgeChunk.__table__.create)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def test_real_vector_ranking_scope_dates_and_fallback(knowledge_db):
    embedder = FakeEmbedding()
    await import_source(source('wheel', '轮椅服务在入口。'), embedder, knowledge_db)
    await import_source(source('hours', '开放时间九点。'), embedder, knowledge_db)
    await import_source(source('expired', '轮椅旧公告。', valid_until='2020-01-01'), embedder, knowledge_db)
    await import_source(source('other', '轮椅其他馆。', place='shuzhuang_garden'), embedder, knowledge_db)
    retriever = PgKnowledgeRetriever(knowledge_db, embedder, model=embedder.model, dimensions=2)
    evidence = await retriever.retrieve('厦门', ['厦门市博物馆主馆'], '轮椅', date(2026, 10, 20))
    assert evidence[0]['source_id'] == 'wheel'
    assert datetime.fromisoformat(evidence[0]['fetched_at']) == datetime.fromisoformat('2026-10-20T00:00:00+08:00')
    assert {row['source_id'] for row in evidence} == {'wheel', 'hours'}
    assert all(row['retrieval_mode'] == 'hybrid' for row in evidence)

    semantic = await retriever.retrieve('厦门', ['厦门市博物馆主馆'], '行动不便')
    assert semantic[0]['source_id'] == 'wheel'

    async def unavailable(_):
        raise RuntimeError('provider down')
    embedder.embed = unavailable
    retriever = PgKnowledgeRetriever(knowledge_db, embedder, model=embedder.model, dimensions=2)
    evidence = await retriever.retrieve('厦门', ['厦门市博物馆主馆'], '轮椅')
    assert [row['source_id'] for row in evidence] == ['wheel']
    assert evidence[0]['retrieval_mode'] == 'keyword_fallback'


async def test_shuzhuang_early_closure_retrieved_only_on_announced_day(knowledge_db):
    sources = Path(__file__).resolve().parents[2] / 'knowledge/xiamen/sources'
    notice = 'shuzhuang-2026-12-03-early-closure'
    usual_sources = {'shuzhuang-guide', 'shuzhuang-hours-notice'}
    embedder = FakeEmbedding()
    for identifier in sorted(usual_sources | {notice}):
        await import_source(json.loads((sources / f'{identifier}.json').read_text()), embedder, knowledge_db)

    retriever = PgKnowledgeRetriever(knowledge_db, embedder, model=embedder.model, dimensions=2)
    for day, expected in [(2, usual_sources), (3, usual_sources | {notice}), (4, usual_sources)]:
        rows = await retriever.retrieve('厦门', ['菽庄花园'], '开放时间', date(2026, 12, day))
        assert {row['source_id'] for row in rows} == expected

    async def unavailable(_):
        raise RuntimeError('provider down')

    embedder.embed = unavailable
    rows = await retriever.retrieve('厦门', ['菽庄花园'], '游览时间', date(2026, 12, 3))
    assert retriever.last_retrieval_stats['retrieval_mode'] == 'keyword_fallback'
    assert any(row['source_id'] == notice for row in rows)


async def test_failed_import_keeps_old_version_and_success_retains_old_chunk(knowledge_db):
    embedder = FakeEmbedding()
    old_id = await import_source(source('versioned', '轮椅旧规则。'), embedder, knowledge_db)
    original = embedder.embed

    async def unavailable(_):
        raise RuntimeError('provider down')
    embedder.embed = unavailable
    with pytest.raises(RuntimeError):
        await import_source(source('versioned', '轮椅新规则。'), embedder, knowledge_db)
    async with knowledge_db() as session:
        assert (await session.get(KnowledgeDocument, old_id)).active
    embedder.embed = original
    new_id = await import_source(source('versioned', '轮椅新规则。'), embedder, knowledge_db)
    assert new_id != old_id
    async with knowledge_db() as session:
        assert (await session.get(KnowledgeDocument, old_id)).superseded_from is not None
        assert (await session.get(KnowledgeDocument, new_id)).active
        assert len(list((await session.execute(select(KnowledgeChunk))).scalars())) == 2


async def test_future_replacement_keeps_current_rules_until_effective_date(knowledge_db):
    embedder = FakeEmbedding()
    await import_source(source('future-rule', '轮椅当前规则。'), embedder, knowledge_db)
    await import_source({**source('future-rule', '轮椅未来规则。'), 'valid_from': '2099-01-01'}, embedder, knowledge_db)
    retriever = PgKnowledgeRetriever(knowledge_db, embedder, model=embedder.model, dimensions=2)
    current = await retriever.retrieve('厦门', ['厦门市博物馆主馆'], '轮椅')
    future = await retriever.retrieve('厦门', ['厦门市博物馆主馆'], '轮椅', date(2099, 1, 1))
    assert [row['excerpt'] for row in current] == ['轮椅当前规则。']
    assert [row['excerpt'] for row in future] == ['轮椅未来规则。']


async def test_metadata_correction_creates_new_version_even_when_body_unchanged(knowledge_db):
    embedder = FakeEmbedding()
    original = source('metadata', '轮椅服务见预约要求。')
    first = await import_source(original, embedder, knowledge_db)
    corrected = {**original, 'facts': {'reservation_required': True}, 'published_at': '2026-01-01'}
    second = await import_source(corrected, embedder, knowledge_db)
    assert first != second
    async with knowledge_db() as session:
        old = await session.get(KnowledgeDocument, first)
        new = await session.get(KnowledgeDocument, second)
        assert old.facts == {}
        assert new.facts == {'reservation_required': True}
        assert old.version != new.version


async def test_model_change_requires_new_index_version_even_for_new_content(knowledge_db):
    embedder = FakeEmbedding()
    await import_source(source('model-version', '轮椅旧模型规则。'), embedder, knowledge_db)
    embedder.model = 'different-model'
    with pytest.raises(ValueError, match='new index version'):
        await import_source(source('model-version', '轮椅新模型规则。'), embedder, knowledge_db)


async def test_index_manifest_tracks_actual_imported_versions_without_embedding_requests(knowledge_db):
    embedder = FakeEmbedding()
    retriever = PgKnowledgeRetriever(knowledge_db, embedder, model=embedder.model, dimensions=2)
    empty = await retriever.describe_index()
    assert empty['document_count'] == 0
    await import_source(source('manifest', '轮椅服务位于入口。'), embedder, knowledge_db)
    first = await retriever.describe_index()
    assert first['status'] == 'captured' and first['document_count'] == 1
    assert first['digest'] != empty['digest']
    assert await retriever.describe_index() == first
    await import_source(source('manifest', '轮椅服务位于服务台。'), embedder, knowledge_db)
    assert (await retriever.describe_index())['digest'] != first['digest']


async def test_strategy_comparison_skips_unused_paths_and_reports_empty_failure(knowledge_db):
    embedder = FakeEmbedding()
    await import_source(source('strategy', '轮椅服务在入口。'), embedder, knowledge_db)
    retriever = PgKnowledgeRetriever(knowledge_db, embedder, model=embedder.model, dimensions=2)
    keyword = await retriever.retrieve('厦门', ['厦门市博物馆主馆'], '轮椅', strategy='keyword')
    assert keyword[0]['retrieval_mode'] == 'keyword'
    assert retriever.last_retrieval_stats['embedding_requests'] == 0
    assert retriever.last_retrieval_stats['vector_candidates'] == 0
    vector = await retriever.retrieve('厦门', ['厦门市博物馆主馆'], '轮椅', strategy='vector')
    assert vector[0]['retrieval_mode'] == 'vector'
    assert retriever.last_retrieval_stats['embedding_requests'] == 1
    assert retriever.last_retrieval_stats['keyword_candidates'] == 0
    await retriever.retrieve('厦门', ['厦门市博物馆主馆'], '轮椅', strategy='hybrid')
    assert retriever.last_retrieval_stats['embedding_requests'] == 0
    assert retriever.last_retrieval_stats['cache_hit']

    async def unavailable(_):
        raise RuntimeError('provider down')
    embedder.embed = unavailable
    empty = await retriever.retrieve('厦门', ['厦门市博物馆主馆'], '未缓存查询', strategy='vector')
    assert empty == []
    assert retriever.last_retrieval_stats['retrieval_mode'] == 'vector_unavailable'
    assert retriever.last_retrieval_stats['keyword_candidates'] == 0
    assert retriever.last_retrieval_stats['embedding_requests'] == 1
