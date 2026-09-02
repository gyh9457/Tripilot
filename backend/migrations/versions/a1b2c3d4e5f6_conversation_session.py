"""conversation session

Revision ID: a1b2c3d4e5f6
Revises: 049eaf2de0a6
Create Date: 2026-09-02 17:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel


revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, None] = '049eaf2de0a6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 清空存量测试数据（用户确认全部为测试数据，无影响）。
    # ⚠️ 部署前警示：以下三行 DELETE 会在「每个 apply 本迁移的环境」执行；
    #    若目标环境可能含真实行程数据，务必先移除这三行再升级，否则将误删。
    op.execute("DELETE FROM trip_items")
    op.execute("DELETE FROM days")
    op.execute("DELETE FROM trips")

    op.create_table(
        'conversations',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_conversations_user_id', 'conversations', ['user_id'], unique=False)

    op.create_table(
        'messages',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('conversation_id', sa.Uuid(), nullable=False),
        sa.Column('role', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_messages_conversation_id', 'messages', ['conversation_id'], unique=False)

    op.add_column('trips', sa.Column('conversation_id', sa.Uuid(), nullable=True))
    op.create_index('ix_trips_conversation_id', 'trips', ['conversation_id'], unique=False)
    op.create_foreign_key(
        'fk_trips_conversation_id', 'trips', 'conversations',
        ['conversation_id'], ['id'],
    )


def downgrade() -> None:
    op.drop_constraint('fk_trips_conversation_id', 'trips', type_='foreignkey')
    op.drop_index('ix_trips_conversation_id', table_name='trips')
    op.drop_column('trips', 'conversation_id')
    op.drop_index('ix_messages_conversation_id', table_name='messages')
    op.drop_table('messages')
    op.drop_index('ix_conversations_user_id', table_name='conversations')
    op.drop_table('conversations')
