"""trip status 2state

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-09-04 23:30:00.000000

将 trips.status 收敛到 PLANNING/GENERATED 两态,新增 trips.deleted_at 软删列,
新增 messages.type 列(首个登记值为 GENERATION_FAILED)。
参见 openspec/changes/trip-status-2state/。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c3d4e5f6a7b8'
down_revision: Union[str, None] = 'b2c3d4e5f6a7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# 既有枚举值与新状态值的映射。架构决策见 design.md 决策 1。
LEGACY_TO_PLANNING = ('generating', 'failed')
LEGACY_TO_GENERATED = ('draft', 'confirmed', 'archived')


def upgrade() -> None:
    bind = op.get_bind()

    # 1. 加 deleted_at 软删列(nullable,不收紧,见 design.md 决策 6)
    op.add_column('trips', sa.Column('deleted_at', sa.DateTime(), nullable=True))

    # 2. status 6 -> 2 重映射(决策 1:按明确映射转换,不回填历史失败消息)
    #    空表上 UPDATE 影响 0 行,但保留作为默认值陷阱与未来 seed 防御。
    for legacy in LEGACY_TO_PLANNING:
        bind.execute(
            sa.text("UPDATE trips SET status = 'planning' WHERE status = :old"),
            {'old': legacy},
        )
    for legacy in LEGACY_TO_GENERATED:
        bind.execute(
            sa.text("UPDATE trips SET status = 'generated' WHERE status = :old"),
            {'old': legacy},
        )

    # 3. 加 messages.type 列(nullable,无 DB CHECK,见设计决策 5)。
    #    VARCHAR(32) 与 ConversationSession.MAX_TYPE_LEN 对齐的余量。
    op.add_column('messages', sa.Column('type', sa.String(length=32), nullable=True))

    # 4. 末尾防御校验:拒绝任何漏网的旧 enum 值。
    #    失败即迁移失败——避免应用层 ValueError 崩溃 500。
    bind.execute(sa.text("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM trips
                WHERE status NOT IN ('planning', 'generated')
            ) THEN
                RAISE EXCEPTION
                    'trips.status contains legacy values after migration; '
                    'expected only planning/generated';
            END IF;
        END $$;
    """))


def downgrade() -> None:
    # 反向降级尽量恢复 schema,不保证数据语义完整。
    # 软删列删除会丢历史软删标记;status 回退无意义(枚举已砍)。
    op.drop_column('messages', 'type')
    op.drop_column('trips', 'deleted_at')
