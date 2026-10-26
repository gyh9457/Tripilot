"""Offline reviewed-source import; publish only after the full vector set is ready."""
import argparse
import asyncio
import hashlib
import json
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlmodel import col

from src.infrastructure.config import settings
from src.infrastructure.knowledge.embedding import EmbeddingClient, validate_vectors
from src.infrastructure.knowledge.models import KnowledgeChunk, KnowledgeDocument
from src.infrastructure.knowledge.retrieval import ALIASES, tokenize, validated_citation_scopes
from src.infrastructure.persistence.database import bounded_session, get_session_factory


def verify_provenance(source: dict) -> None:
    root = Path(__file__).resolve().parents[3] / 'knowledge' / 'xiamen'
    manifest = json.loads((root / 'sources.yaml').read_text())
    for record in manifest['sources']:
        audited = json.loads((root / record['path']).read_text())
        if all(source.get(key) == audited.get(key) for key in ('url', 'publisher', 'place_id')):
            return
    raise ValueError('Source provenance is absent from the audited URL/publisher/place allowlist')


def prepare_source(source: dict) -> dict:
    if source.get('reviewed') is not True or source.get('place_id') not in ALIASES:
        raise ValueError('Only reviewed official sources in the supported scope may be imported')
    text = source['text'].strip()
    if not text or len(text) > 12000:
        raise ValueError('Sources must contain a complete rule unit of at most 12000 characters')
    validated_citation_scopes(source.get('source_id'), source['place_id'],
                              source.get('facts', {}), text,
                              url=source.get('url'), publisher=source.get('publisher'))
    text_hash = hashlib.sha256(text.encode()).hexdigest()
    identity = {key: source.get(key) for key in (
        'source_id', 'place_id', 'title', 'publisher', 'url', 'category',
        'published_at', 'valid_from', 'valid_until', 'facts',
    )}
    identity['text'] = text
    digest = hashlib.sha256(json.dumps(identity, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    version = digest
    # These small reviewed excerpts form one rule unit: conditions and exceptions stay together.
    chunk_id = f"{source['source_id']}:{version[:12]}:p001"
    return {'text_hash': text_hash, 'content_hash': digest, 'version': version, 'chunks': [(chunk_id, text)]}


def _date(value):
    return date.fromisoformat(value) if value else None


async def _assert_index_space(session, embedding_client):
    incompatible = (await session.execute(select(col(KnowledgeDocument.id)).where(
        col(KnowledgeDocument.index_version) == settings.embedding_index_version,
        or_(col(KnowledgeDocument.model) != embedding_client.model,
            col(KnowledgeDocument.dimensions) != embedding_client.dimensions),
    ).limit(1))).first()
    if incompatible:
        raise ValueError('Model changes require a new index version')


async def import_source(source: dict, embedding_client, session_factory=None):
    prepared = prepare_source(source)
    verify_provenance(source)
    factory = session_factory or get_session_factory()
    async with bounded_session(factory) as session:
        await _assert_index_space(session, embedding_client)
        existing = (await session.execute(select(KnowledgeDocument).where(
            col(KnowledgeDocument.source_id) == source['source_id'],
            col(KnowledgeDocument.content_hash) == prepared['content_hash'],
            col(KnowledgeDocument.index_version) == settings.embedding_index_version,
        ))).scalars().first()
        if existing:
            if existing.model != embedding_client.model or existing.dimensions != embedding_client.dimensions:
                raise ValueError('Model changes require a new index version')
            return existing.id
    # Metadata corrections reuse compatible text vectors, while retaining a new document identity.
    async with bounded_session(factory) as session:
        cached = (await session.execute(select(KnowledgeChunk).join(
            KnowledgeDocument, col(KnowledgeChunk.document_id) == col(KnowledgeDocument.id),
        ).where(
            col(KnowledgeDocument.text_hash) == prepared['text_hash'],
            col(KnowledgeDocument.index_version) == settings.embedding_index_version,
            col(KnowledgeDocument.model) == embedding_client.model,
            col(KnowledgeDocument.dimensions) == embedding_client.dimensions,
        ))).scalars().first()
        vectors = [list(cached.embedding)] if cached else None
    # Supplier failure leaves the old active document untouched.
    if vectors is None:
        vectors = validate_vectors(
            await embedding_client.embed([text for _, text in prepared['chunks']]),
            len(prepared['chunks']), embedding_client.dimensions,
        )
    doc = KnowledgeDocument(
        source_id=source['source_id'], attraction_id=source['place_id'],
        category=source.get('category', 'rules'), title=source['title'],
        publisher=source['publisher'], url=source['url'],
        fetched_at=datetime.fromisoformat(source['retrieved_at']),
        official_updated_at=_date(source.get('published_at')),
        valid_from=_date(source.get('valid_from')), valid_until=_date(source.get('valid_until')),
        text_hash=prepared['text_hash'], content_hash=prepared['content_hash'], version=prepared['version'], snapshot=source['text'],
        index_version=settings.embedding_index_version, model=embedding_client.model,
        dimensions=embedding_client.dimensions, facts=source.get('facts', {}), active=False,
    )
    async with bounded_session(factory) as session:
        # Serialize source replacements without holding a connection during embedding.
        from sqlalchemy import text
        await session.execute(text('SELECT pg_advisory_xact_lock(hashtext(:index))'), {'index': doc.index_version})
        await _assert_index_space(session, embedding_client)
        await session.execute(text('SELECT pg_advisory_xact_lock(hashtext(:source))'), {'source': doc.source_id})
        duplicate = (await session.execute(select(KnowledgeDocument).where(
            col(KnowledgeDocument.source_id) == doc.source_id,
            col(KnowledgeDocument.content_hash) == doc.content_hash,
            col(KnowledgeDocument.index_version) == doc.index_version,
        ))).scalars().first()
        if duplicate:
            return duplicate.id
        session.add(doc)
        await session.flush()
        for (identifier, excerpt), vector in zip(prepared['chunks'], vectors, strict=True):
            session.add(KnowledgeChunk(
                id=f'{identifier}:{doc.index_version}', document_id=doc.id,
                paragraph_id='p001', excerpt=excerpt, keywords=' '.join(tokenize(excerpt)),
                embedding=vector,
            ))
        await session.flush()
        previous = list((await session.execute(select(KnowledgeDocument).where(
            col(KnowledgeDocument.source_id) == doc.source_id,
            col(KnowledgeDocument.index_version) == doc.index_version,
            col(KnowledgeDocument.id) != doc.id,
            col(KnowledgeDocument.active).is_(True),
        ))).scalars())
        doc.retrieval_from = doc.valid_from or (
            datetime.now(ZoneInfo('Asia/Shanghai')).date() if previous else None
        )
        start = doc.retrieval_from or date.min
        later = [old.retrieval_from for old in previous if old.retrieval_from and old.retrieval_from > start]
        doc.superseded_from = min(later) if later else None
        for old in previous:
            old_start = old.retrieval_from or date.min
            if old_start == start:
                old.active = False
            elif old_start < start and (old.superseded_from is None or old.superseded_from > start):
                old.superseded_from = start
        doc.active = True
        await session.commit()
    return doc.id


async def _main(paths):
    client = EmbeddingClient(offline=True)
    for filename in paths:
        source = json.loads(Path(filename).read_text())
        identifier = await import_source(source, client)
        print(f"Imported {source['source_id']}: {identifier}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sources', nargs='+')
    asyncio.run(_main(parser.parse_args().sources))
