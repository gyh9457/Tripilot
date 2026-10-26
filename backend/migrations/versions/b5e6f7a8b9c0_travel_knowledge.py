"""Versioned official knowledge snapshots and exact pgvector retrieval.

Revision ID: b5e6f7a8b9c0
Revises: b4d5e6f7a8b9
"""
import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision = 'b5e6f7a8b9c0'
down_revision = 'b4d5e6f7a8b9'
branch_labels = None
depends_on = None


def upgrade():
    op.execute('CREATE EXTENSION IF NOT EXISTS vector')
    # Rollback deliberately retains source history; upgrading again must preserve it too.
    if not sa.inspect(op.get_bind()).has_table('knowledge_documents'):
        op.create_table(
            'knowledge_documents',
            sa.Column('id', sa.Uuid(), primary_key=True),
            sa.Column('source_id', sa.String(), nullable=False),
            sa.Column('city', sa.String(), nullable=False),
            sa.Column('attraction_id', sa.String(), nullable=False),
            sa.Column('category', sa.String(), nullable=False),
            sa.Column('title', sa.String(), nullable=False),
            sa.Column('publisher', sa.String(), nullable=False),
            sa.Column('url', sa.String(), nullable=False),
            sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('official_updated_at', sa.Date(), nullable=True),
            sa.Column('valid_from', sa.Date(), nullable=True),
            sa.Column('valid_until', sa.Date(), nullable=True),
            sa.Column('text_hash', sa.String(), nullable=False),
            sa.Column('retrieval_from', sa.Date(), nullable=True),
            sa.Column('superseded_from', sa.Date(), nullable=True),
            sa.Column('content_hash', sa.String(), nullable=False),
            sa.Column('version', sa.String(), nullable=False),
            sa.Column('snapshot', sa.Text(), nullable=False),
            sa.Column('index_version', sa.String(), nullable=False),
            sa.Column('model', sa.String(), nullable=False),
            sa.Column('dimensions', sa.Integer(), nullable=False),
            sa.Column('active', sa.Boolean(), nullable=False),
            sa.Column('facts', sa.JSON(), nullable=False),
            sa.UniqueConstraint('source_id', 'content_hash', 'index_version'),
        )
        for column in ('source_id', 'attraction_id'):
            op.create_index(f'ix_knowledge_documents_{column}', 'knowledge_documents', [column])
    if not sa.inspect(op.get_bind()).has_table('knowledge_chunks'):
        op.create_table(
            'knowledge_chunks',
            sa.Column('id', sa.String(), primary_key=True),
            sa.Column('document_id', sa.Uuid(), sa.ForeignKey('knowledge_documents.id'), nullable=False),
            sa.Column('paragraph_id', sa.String(), nullable=False),
            sa.Column('excerpt', sa.Text(), nullable=False),
            sa.Column('keywords', sa.Text(), nullable=False),
            sa.Column('embedding', Vector(), nullable=False),
            sa.UniqueConstraint('document_id', 'paragraph_id'),
        )
        op.create_index('ix_knowledge_chunks_document_id', 'knowledge_chunks', ['document_id'])


def downgrade():
    # Preserve historical source snapshots and the potentially shared vector extension.
    pass
