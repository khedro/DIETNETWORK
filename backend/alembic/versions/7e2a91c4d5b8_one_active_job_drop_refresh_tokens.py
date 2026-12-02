"""one active job per user; drop unused refresh_tokens

Revision ID: 7e2a91c4d5b8
Revises: 5c1d2e7a9b40
Create Date: 2026-12-02 00:00:00.000000

Partial unique index: at most one queued/running job per user. The upload
route already checks this, but only before saving the files, so two uploads
sent at once could both pass; the index makes Postgres refuse the second.

refresh_tokens was never used (sessions are a sliding 30-minute cookie,
see app/deps.py).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7e2a91c4d5b8'
down_revision: Union[str, None] = '5c1d2e7a9b40'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        'uq_jobs_one_active_per_user',
        'jobs',
        ['user_id'],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )
    op.drop_index('ix_refresh_tokens_user_id', table_name='refresh_tokens')
    op.drop_table('refresh_tokens')


def downgrade() -> None:
    op.create_table('refresh_tokens',
    sa.Column('id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('user_id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('token_hash', sa.String(length=255), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_hash')
    )
    op.create_index('ix_refresh_tokens_user_id', 'refresh_tokens', ['user_id'], unique=False)
    op.drop_index('uq_jobs_one_active_per_user', table_name='jobs')
