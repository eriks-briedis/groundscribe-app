"""Accounts: users, sessions, one-time links and sign-in attempts; owners become foreign keys.

Revision ID: 0002_accounts
Revises: 0001_baseline
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import groundscribe.db


# revision identifiers, used by Alembic.
revision: str = '0002_accounts'
down_revision: Union[str, Sequence[str], None] = '0001_baseline'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('sign_in_attempts',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('login', sa.String(), nullable=False),
    sa.Column('client_address', sa.String(), nullable=False),
    sa.Column('succeeded', sa.Boolean(), nullable=False),
    sa.Column('attempted_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('sign_in_attempts', schema=None) as batch_op:
        batch_op.create_index('ix_sign_in_attempts_client_address_attempted_at', ['client_address', 'attempted_at'], unique=False)
        batch_op.create_index('ix_sign_in_attempts_login_attempted_at', ['login', 'attempted_at'], unique=False)

    op.create_table('users',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('login', sa.String(), nullable=False),
    sa.Column('display_name', sa.String(), nullable=False),
    sa.Column('password_hash', sa.String(), nullable=True),
    sa.Column('role', sa.Enum('administrator', 'user', name='role', native_enum=False, length=32), nullable=False),
    sa.Column('disabled_at', groundscribe.db.UTCDateTime(), nullable=True),
    sa.Column('created_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('password_changed_at', groundscribe.db.UTCDateTime(), nullable=True),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('login', name='uq_users_login')
    )
    op.create_table('sessions',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('user_id', sa.String(), nullable=False),
    sa.Column('token_hash', sa.String(), nullable=False),
    sa.Column('created_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('last_seen_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('expires_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('revoked_at', groundscribe.db.UTCDateTime(), nullable=True),
    sa.Column('user_agent', sa.String(), nullable=False),
    sa.Column('label', sa.String(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_sessions_user_id_users'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_hash', name='uq_sessions_token_hash')
    )
    with op.batch_alter_table('sessions', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_sessions_user_id'), ['user_id'], unique=False)

    op.create_table('setup_tokens',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('user_id', sa.String(), nullable=False),
    sa.Column('token_hash', sa.String(), nullable=False),
    sa.Column('purpose', sa.Enum('setup', 'reset', name='tokenpurpose', native_enum=False, length=32), nullable=False),
    sa.Column('created_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('expires_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('used_at', groundscribe.db.UTCDateTime(), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_setup_tokens_user_id_users'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_hash', name='uq_setup_tokens_token_hash')
    )
    with op.batch_alter_table('setup_tokens', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_setup_tokens_user_id'), ['user_id'], unique=False)

    # No user existed before this revision, so an owner recorded until now names
    # nobody and could not satisfy the new foreign keys.
    op.execute("UPDATE jobs SET user_id = NULL")
    op.execute("UPDATE operations SET user_id = NULL")

    with op.batch_alter_table('jobs', schema=None) as batch_op:
        batch_op.create_foreign_key('fk_jobs_user_id_users', 'users', ['user_id'], ['id'])

    with op.batch_alter_table('operations', schema=None) as batch_op:
        batch_op.create_foreign_key('fk_operations_user_id_users', 'users', ['user_id'], ['id'])



def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('operations', schema=None) as batch_op:
        batch_op.drop_constraint('fk_operations_user_id_users', type_='foreignkey')

    with op.batch_alter_table('jobs', schema=None) as batch_op:
        batch_op.drop_constraint('fk_jobs_user_id_users', type_='foreignkey')

    with op.batch_alter_table('setup_tokens', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_setup_tokens_user_id'))

    op.drop_table('setup_tokens')
    with op.batch_alter_table('sessions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_sessions_user_id'))

    op.drop_table('sessions')
    op.drop_table('users')
    with op.batch_alter_table('sign_in_attempts', schema=None) as batch_op:
        batch_op.drop_index('ix_sign_in_attempts_login_attempted_at')
        batch_op.drop_index('ix_sign_in_attempts_client_address_attempted_at')

    op.drop_table('sign_in_attempts')
