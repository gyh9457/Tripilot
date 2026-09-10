"""conversation item actions: title override + soft delete

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-09-10 10:00:00.000000

为会话列表项的「重命名 / 删除」补全数据支撑:
- conversations.title: 可空,用户显式重命名后优先于首条消息派生(覆盖语义)。
- conversations.deleted_at: 可空,软删标记(与 trips.deleted_at 约定一致,删除不物理删除)。
参见 openspec/changes/conversation-item-actions/。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e5f6a7b8c9d0'
down_revision: Union[str, None] = 'd4e5f6a7b8c9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. 标题覆盖列(nullable,可空表示回退到首条消息派生)。
    op.add_column(
        'conversations',
        sa.Column('title', sa.String(length=255), nullable=True),
    )
    # 2. 软删列(nullable,带索引,便于列表过滤)。
    op.add_column(
        'conversations',
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_conversations_deleted_at', 'conversations', ['deleted_at'])


def downgrade() -> None:
    op.drop_index('ix_conversations_deleted_at', table_name='conversations')
    op.drop_column('conversations', 'deleted_at')
    op.drop_column('conversations', 'title')
