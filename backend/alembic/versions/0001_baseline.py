"""Baseline schema: artefact snapshots, jobs and their events, operations and model invocations.

Revision ID: 0001_baseline
Revises:
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import groundscribe.db


# revision identifiers, used by Alembic.
revision: str = '0001_baseline'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('artifact_snapshots',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('schema_version', sa.Integer(), nullable=False),
    sa.Column('created_by_operation_id', sa.String(), nullable=True),
    sa.Column('artifact_type', sa.Enum('effective_request', 'raw_response', 'parsed_response', name='artifacttype', native_enum=False, length=32), nullable=False),
    sa.Column('content_hash', sa.String(), nullable=False),
    sa.Column('content_location', sa.String(), nullable=False),
    sa.Column('size', sa.Integer(), nullable=False),
    sa.Column('parent_snapshot_id', sa.String(), nullable=True),
    sa.ForeignKeyConstraint(['parent_snapshot_id'], ['artifact_snapshots.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('jobs',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('kind', sa.String(), nullable=False),
    sa.Column('status', sa.Enum('pending', 'running', 'succeeded', 'failed', 'cancelled', 'superseded', name='jobstatus', native_enum=False, length=32), nullable=False),
    sa.Column('user_id', sa.String(), nullable=True),
    sa.Column('project_id', sa.String(), nullable=True),
    sa.Column('dedupe_key', sa.String(), nullable=False),
    sa.Column('active_key', sa.String(), nullable=True),
    sa.Column('payload', sa.JSON(), nullable=False),
    sa.Column('result', sa.JSON(), nullable=False),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('max_attempts', sa.Integer(), nullable=False),
    sa.Column('claimed_by', sa.String(), nullable=True),
    sa.Column('claimed_at', groundscribe.db.UTCDateTime(), nullable=True),
    sa.Column('heartbeat_at', groundscribe.db.UTCDateTime(), nullable=True),
    sa.Column('created_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('completed_at', groundscribe.db.UTCDateTime(), nullable=True),
    sa.Column('superseded_by_id', sa.String(), nullable=True),
    sa.Column('error_type', sa.String(), nullable=True),
    sa.Column('error_message', sa.String(), nullable=True),
    sa.ForeignKeyConstraint(['superseded_by_id'], ['jobs.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('active_key', name='uq_jobs_active_key')
    )
    with op.batch_alter_table('jobs', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_jobs_project_id'), ['project_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_jobs_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_jobs_user_id'), ['user_id'], unique=False)

    op.create_table('operations',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('kind', sa.String(), nullable=False),
    sa.Column('user_id', sa.String(), nullable=True),
    sa.Column('project_id', sa.String(), nullable=True),
    sa.Column('status', sa.Enum('running', 'succeeded', 'failed', 'cancelled', name='operationstatus', native_enum=False, length=32), nullable=False),
    sa.Column('started_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('completed_at', groundscribe.db.UTCDateTime(), nullable=True),
    sa.Column('error', sa.String(), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('operations', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_operations_project_id'), ['project_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_operations_user_id'), ['user_id'], unique=False)

    op.create_table('job_events',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('job_id', sa.String(), nullable=False),
    sa.Column('sequence', sa.Integer(), nullable=False),
    sa.Column('type', sa.String(), nullable=False),
    sa.Column('payload', sa.JSON(), nullable=False),
    sa.Column('created_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('job_id', 'sequence', name='uq_job_events_job_sequence')
    )
    op.create_table('model_invocations',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('operation_id', sa.String(), nullable=False),
    sa.Column('parent_invocation_id', sa.String(), nullable=True),
    sa.Column('attempt_ordinal', sa.Integer(), nullable=False),
    sa.Column('retry_type', sa.Enum('network', 'rate_limit', 'provider_error', 'invalid_schema', 'content_repair', name='retrytype', native_enum=False, length=32), nullable=True),
    sa.Column('outcome', sa.Enum('accepted', 'invalid_json', 'invalid_schema', 'truncated', 'refused', 'timeout', 'provider_error', 'rate_limited', 'cancelled', name='invocationoutcome', native_enum=False, length=32), nullable=False),
    sa.Column('api_type', sa.String(), nullable=False),
    sa.Column('model', sa.String(), nullable=False),
    sa.Column('model_connection_id', sa.String(), nullable=True),
    sa.Column('template_id', sa.String(), nullable=False),
    sa.Column('template_version', sa.String(), nullable=False),
    sa.Column('request_snapshot_id', sa.String(), nullable=True),
    sa.Column('raw_response_snapshot_id', sa.String(), nullable=True),
    sa.Column('parsed_response_snapshot_id', sa.String(), nullable=True),
    sa.Column('input_tokens', sa.Integer(), nullable=False),
    sa.Column('output_tokens', sa.Integer(), nullable=False),
    sa.Column('cached_input_tokens', sa.Integer(), nullable=True),
    sa.Column('reasoning_tokens', sa.Integer(), nullable=True),
    sa.Column('started_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('completed_at', groundscribe.db.UTCDateTime(), nullable=True),
    sa.Column('error_message', sa.String(), nullable=True),
    sa.ForeignKeyConstraint(['operation_id'], ['operations.id'], ),
    sa.ForeignKeyConstraint(['parent_invocation_id'], ['model_invocations.id'], ),
    sa.ForeignKeyConstraint(['parsed_response_snapshot_id'], ['artifact_snapshots.id'], ),
    sa.ForeignKeyConstraint(['raw_response_snapshot_id'], ['artifact_snapshots.id'], ),
    sa.ForeignKeyConstraint(['request_snapshot_id'], ['artifact_snapshots.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('model_invocations', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_model_invocations_operation_id'), ['operation_id'], unique=False)



def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('model_invocations', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_model_invocations_operation_id'))

    op.drop_table('model_invocations')
    op.drop_table('job_events')
    with op.batch_alter_table('operations', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_operations_user_id'))
        batch_op.drop_index(batch_op.f('ix_operations_project_id'))

    op.drop_table('operations')
    with op.batch_alter_table('jobs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_jobs_user_id'))
        batch_op.drop_index(batch_op.f('ix_jobs_status'))
        batch_op.drop_index(batch_op.f('ix_jobs_project_id'))

    op.drop_table('jobs')
    op.drop_table('artifact_snapshots')
