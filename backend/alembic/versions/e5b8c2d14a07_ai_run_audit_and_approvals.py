"""AI run audit trail and procurement approvals

Adds:
- ai_runs: one row per execution of the agent pipeline (model, versions,
  outcome), referenced by agent_runs and ai_recommendations.
- agent_runs.run_id / agent_runs.model and ai_recommendations.run_id /
  ai_recommendations.model: link persisted steps and recommendations to
  the run that produced them (null for seed data).
- procurement_approvals: the buyer's recorded, idempotent approval.

Revision ID: e5b8c2d14a07
Revises: 7d3e1f0a9b42
Create Date: 2026-12-12 00:00:01.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'e5b8c2d14a07'
down_revision: str | None = '7d3e1f0a9b42'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'ai_runs',
        sa.Column('id', sa.String(length=64), nullable=False),
        sa.Column('requisition_id', sa.String(length=36), nullable=False),
        sa.Column('thread_id', sa.String(length=200), nullable=False),
        sa.Column('status', sa.Enum('RUNNING', 'COMPLETED', 'FAILED', name='airunstatus'), nullable=False),
        sa.Column('model', sa.String(length=200), nullable=True),
        sa.Column('graph_version', sa.String(length=100), nullable=False),
        sa.Column('prompt_version', sa.String(length=100), nullable=False),
        sa.Column('error_code', sa.String(length=100), nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['requisition_id'], ['requisitions.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_ai_runs_requisition_id'), 'ai_runs', ['requisition_id'], unique=False)

    op.add_column('agent_runs', sa.Column('run_id', sa.String(length=64), nullable=True))
    op.add_column('agent_runs', sa.Column('model', sa.String(length=200), nullable=True))
    op.create_index(op.f('ix_agent_runs_run_id'), 'agent_runs', ['run_id'], unique=False)
    op.create_foreign_key('fk_agent_runs_run_id_ai_runs', 'agent_runs', 'ai_runs', ['run_id'], ['id'])

    op.add_column('ai_recommendations', sa.Column('run_id', sa.String(length=64), nullable=True))
    op.add_column('ai_recommendations', sa.Column('model', sa.String(length=200), nullable=True))
    op.create_foreign_key(
        'fk_ai_recommendations_run_id_ai_runs', 'ai_recommendations', 'ai_runs', ['run_id'], ['id']
    )

    op.create_table(
        'procurement_approvals',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('requisition_id', sa.String(length=36), nullable=False),
        sa.Column('supplier_id', sa.String(length=36), nullable=False),
        sa.Column('recommended_supplier_id', sa.String(length=36), nullable=True),
        sa.Column('overrides_recommendation', sa.Boolean(), nullable=False),
        sa.Column('note', sa.Text(), nullable=False),
        sa.Column('total_value_amount', sa.Float(), nullable=True),
        sa.Column('total_value_currency', sa.String(length=3), nullable=True),
        sa.Column('idempotency_key', sa.String(length=100), nullable=False),
        sa.Column('approved_by_id', sa.String(length=36), nullable=True),
        sa.Column('approved_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['requisition_id'], ['requisitions.id']),
        sa.ForeignKeyConstraint(['supplier_id'], ['suppliers.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('idempotency_key'),
    )
    op.create_index(
        op.f('ix_procurement_approvals_requisition_id'), 'procurement_approvals', ['requisition_id'], unique=True
    )


def downgrade() -> None:
    op.drop_index(op.f('ix_procurement_approvals_requisition_id'), table_name='procurement_approvals')
    op.drop_table('procurement_approvals')

    op.drop_constraint('fk_ai_recommendations_run_id_ai_runs', 'ai_recommendations', type_='foreignkey')
    op.drop_column('ai_recommendations', 'model')
    op.drop_column('ai_recommendations', 'run_id')

    op.drop_constraint('fk_agent_runs_run_id_ai_runs', 'agent_runs', type_='foreignkey')
    op.drop_index(op.f('ix_agent_runs_run_id'), table_name='agent_runs')
    op.drop_column('agent_runs', 'model')
    op.drop_column('agent_runs', 'run_id')

    op.drop_index(op.f('ix_ai_runs_requisition_id'), table_name='ai_runs')
    op.drop_table('ai_runs')
    sa.Enum(name='airunstatus').drop(op.get_bind(), checkfirst=True)
