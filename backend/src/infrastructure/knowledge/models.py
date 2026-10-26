"""Versioned document snapshots; retired documents remain resolvable by citation ID."""
from datetime import date, datetime
from uuid import UUID, uuid4

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, Column, DateTime, Text, UniqueConstraint
from sqlmodel import Field, SQLModel


class KnowledgeDocument(SQLModel, table=True):
    __tablename__ = 'knowledge_documents'  # type: ignore[assignment]
    __table_args__ = (UniqueConstraint('source_id', 'content_hash', 'index_version'),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    source_id: str = Field(index=True)
    city: str = '厦门'
    attraction_id: str = Field(index=True)
    category: str = 'rules'
    title: str
    publisher: str
    url: str
    fetched_at: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False))
    official_updated_at: date | None = None
    valid_from: date | None = None
    valid_until: date | None = None
    text_hash: str
    retrieval_from: date | None = None
    superseded_from: date | None = None
    content_hash: str
    version: str
    snapshot: str = Field(sa_column=Column(Text, nullable=False))
    index_version: str
    model: str
    dimensions: int
    active: bool = False
    facts: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))


class KnowledgeChunk(SQLModel, table=True):
    __tablename__ = 'knowledge_chunks'  # type: ignore[assignment]
    __table_args__ = (UniqueConstraint('document_id', 'paragraph_id'),)

    id: str = Field(primary_key=True)
    document_id: UUID = Field(foreign_key='knowledge_documents.id', index=True)
    paragraph_id: str
    excerpt: str = Field(sa_column=Column(Text, nullable=False))
    keywords: str = Field(sa_column=Column(Text, nullable=False))
    embedding: list[float] = Field(sa_column=Column(Vector(), nullable=False))
