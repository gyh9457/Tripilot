"""Persist official travel knowledge evidence on itinerary items."""
from alembic import op
import sqlalchemy as sa

revision = 'b6e7f8a9b0c1'
down_revision = 'b5e6f7a8b9c0'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('trip_items', sa.Column('knowledge_evidence', sa.JSON(), nullable=False, server_default='[]'))
    op.add_column('trip_items', sa.Column('knowledge_unknowns', sa.JSON(), nullable=False, server_default='[]'))


def downgrade() -> None:
    op.drop_column('trip_items', 'knowledge_unknowns')
    op.drop_column('trip_items', 'knowledge_evidence')
