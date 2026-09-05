"""trip conversation unique

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-09-04 15:25:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b2c3d4e5f6a7'
down_revision: Union[str, None] = 'a1b2c3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 防御性校验：唯一约束要求 conversation_id 非空的行不能重复。
    # 早期版本的历史数据已由 backend/scripts/delete_historical_trips.py 清空，
    # 此处仅作安全网——若仍检测到重复，显式报错而非静默建失败。
    bind = op.get_bind()
    dup = bind.execute(
        sa.text(
            "SELECT conversation_id, COUNT(*) AS c FROM trips "
            "WHERE conversation_id IS NOT NULL "
            "GROUP BY conversation_id HAVING COUNT(*) > 1"
        )
    ).fetchall()
    if dup:
        raise Exception(
            "存在重复的 conversation_id，无法加唯一约束："
            f"{[(str(r[0]), r[1]) for r in dup]}。"
            "请先运行 backend/scripts/delete_historical_trips.py --apply 清空历史数据。"
        )

    # 旧的普通索引由 a1b2c3d4e5f6 创建，唯一索引会使其冗余，先删后建。
    op.drop_index('ix_trips_conversation_id', table_name='trips')
    op.create_index(
        'uq_trips_conversation_id', 'trips', ['conversation_id'], unique=True
    )


def downgrade() -> None:
    op.drop_index('uq_trips_conversation_id', table_name='trips')
    op.create_index(
        'ix_trips_conversation_id', 'trips', ['conversation_id'], unique=False
    )
