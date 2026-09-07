"""trip status uppercase

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-09-07 21:20:00.000000

将 trips.status 的既存值统一为大写(PLANNING/GENERATED),与领域枚举 TripStatus 的值
及前端 TripStatus 联合类型对齐。此前枚举值为小写(planning/generated),前端按大写
比较,导致状态徽标回退显示英文、且按状态的跳转与筛选全部失效。
"""
from typing import Sequence, Union

from alembic import op


revision: str = 'd4e5f6a7b8c9'
down_revision: Union[str, None] = 'c3d4e5f6a7b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE trips SET status = UPPER(status)")


def downgrade() -> None:
    op.execute("UPDATE trips SET status = LOWER(status)")
