"""Model connections: one per user, with the key encrypted, and recent connection tests.

Revision ID: 0005_model_connections
Revises: 0004_sources
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import groundscribe.db


# revision identifiers, used by Alembic.
revision: str = '0005_model_connections'
down_revision: Union[str, Sequence[str], None] = '0004_sources'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('model_connections',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('user_id', sa.String(), nullable=False),
    sa.Column('name', sa.String(), nullable=False),
    sa.Column('api_type', sa.Enum('openai_compatible', 'anthropic', 'ollama', name='apitype', native_enum=False, length=32), nullable=False),
    sa.Column('base_url', sa.String(), nullable=False),
    sa.Column('api_key_encrypted', sa.String(), nullable=True),
    sa.Column('model', sa.String(), nullable=False),
    sa.Column('structured_output_mode', sa.Enum('native_schema', 'json_mode', 'prompted', 'none', name='structuredoutputmode', native_enum=False, length=32), nullable=True),
    sa.Column('streaming', sa.Boolean(), nullable=True),
    sa.Column('tested_at', groundscribe.db.UTCDateTime(), nullable=True),
    sa.Column('test_report', sa.JSON(), nullable=True),
    sa.Column('created_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('updated_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_model_connections_user_id_users'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', name='uq_model_connections_user_id')
    )
    op.create_table('connection_tests',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('user_id', sa.String(), nullable=False),
    sa.Column('fingerprint', sa.String(), nullable=False),
    sa.Column('report', sa.JSON(), nullable=False),
    sa.Column('structured_output_mode', sa.Enum('native_schema', 'json_mode', 'prompted', 'none', name='structuredoutputmode', native_enum=False, length=32), nullable=True),
    sa.Column('streaming', sa.Boolean(), nullable=True),
    sa.Column('created_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_connection_tests_user_id_users'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('connection_tests', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_connection_tests_user_id'), ['user_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('connection_tests', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_connection_tests_user_id'))

    op.drop_table('connection_tests')
    op.drop_table('model_connections')
