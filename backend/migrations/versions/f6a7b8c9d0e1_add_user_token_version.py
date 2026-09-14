"""add users.token_version for session revocation

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-09-14 14:00:00.000000

为密码重置后的会话吊销提供计数列：
- users.token_version: NOT NULL, 默认 0；重置密码时自增，旧 access/refresh 因版本不匹配而失效。
既有行经 server_default='0' 自动得 0，NOT NULL 安全。
参见 openspec/changes/auth-password-reset/。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f6a7b8c9d0e1'
down_revision: Union[str, None] = 'e5f6a7b8c9d0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'users',
        sa.Column('token_version', sa.Integer(), nullable=False, server_default='0'),
    )


def downgrade() -> None:
    op.drop_column('users', 'token_version')
