"""add days.cover_image for daily trip cover images

Revision ID: a7b8c9d0e1f2
Revises: f6a7b8c9d0e1
Create Date: 2026-09-16 16:40:00.000000

为日级封面图提供存储列：
- days.cover_image: 可空 varchar，存地图服务 POI 图片地址；无图/取图失败为 NULL。

既有行自动为 NULL，前端回退占位，无破坏性；纯加法迁移，回滚仅删列。
参见 openspec/changes/trip-cover-image/。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a7b8c9d0e1f2'
down_revision: Union[str, None] = 'f6a7b8c9d0e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('days', sa.Column('cover_image', sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column('days', 'cover_image')
