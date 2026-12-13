"""Companies, memberships, invitations, audit log and row-level security

Adds:
- organizations, organization_memberships, organization_invitations and
  audit_events;
- sign-in columns on users (auth_subject, email, phone, status, created_at);
- organization_id on every business table. Existing rows move into the
  "Demo Company" (id 'org-demo'), and the shared demo user ('user-demo')
  is created as its approver;
- per-company uniqueness for PR, RFQ, PO, quote and supplier numbers, and
  for approval idempotency keys;
- who approved (procurement_approvals.approved_by_id) and who started an AI
  run (ai_runs.triggered_by_id) now point at users;
- the role `procurenix_app` and a row-level security policy on every
  company table.

How the policies apply: the API connects as the database owner, which RLS
skips. Once a request knows its company, app/core/tenancy.py runs
`SET LOCAL ROLE procurenix_app` and sets `app.organization_id` in every
transaction, so from then on Postgres itself hides other companies' rows.
Migrations and the seed script run as the owner and are unaffected.

The role belongs to the whole Postgres cluster, not this database, so the
downgrade revokes its privileges but leaves it in place.

Revision ID: f3a9c1d27b80
Revises: e5b8c2d14a07
Create Date: 2026-12-13 16:51:10.114813

"""
import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'f3a9c1d27b80'
down_revision: str | None = 'e5b8c2d14a07'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEMO_ORGANIZATION_ID = 'org-demo'
DEMO_USER_ID = 'user-demo'
APP_ROLE = 'procurenix_app'

# Tables that existed before this revision and now belong to a company.
COMPANY_TABLES = (
    'suppliers',
    'supplier_price_history',
    'supplier_transactions',
    'requisitions',
    'rfqs',
    'rfq_recipients',
    'quotes',
    'purchase_orders',
    'po_line_items',
    'deliveries',
    'delivery_timeline_steps',
    'delivery_exceptions',
    'communication_messages',
    'notifications',
    'agent_runs',
    'ai_runs',
    'ai_recommendations',
    'procurement_approvals',
)
# Every table the row-level security policy applies to.
RLS_TABLES = (*COMPANY_TABLES, 'audit_events')

# Numbers that were unique across the whole database and are now unique
# within one company: (table, column, constraint name).
PER_COMPANY_NUMBERS = (
    ('requisitions', 'pr_number', 'uq_requisitions_org_pr_number'),
    ('suppliers', 'code', 'uq_suppliers_org_code'),
    ('rfqs', 'rfq_number', 'uq_rfqs_org_rfq_number'),
    ('purchase_orders', 'po_number', 'uq_purchase_orders_org_po_number'),
    ('quotes', 'quote_reference', 'uq_quotes_org_quote_reference'),
)

organization_kind = postgresql.ENUM('BUYER', 'SUPPLIER', 'BOTH', name='organizationkind', create_type=False)
member_role = postgresql.ENUM('OWNER', 'ADMIN', 'BUYER', 'APPROVER', 'VIEWER', name='memberrole', create_type=False)
user_status = postgresql.ENUM('ACTIVE', 'DISABLED', name='userstatus', create_type=False)
ENUMS = (organization_kind, member_role, user_status)


def _org_fk_name(table: str) -> str:
    return f'fk_{table}_organization_id_organizations'


def upgrade() -> None:
    bind = op.get_bind()
    for enum in ENUMS:
        enum.create(bind, checkfirst=True)

    # --- users: sign-in details -------------------------------------------
    op.add_column('users', sa.Column('auth_subject', sa.String(length=255), nullable=True))
    op.add_column('users', sa.Column('email', sa.String(length=320), nullable=True))
    op.add_column('users', sa.Column('phone', sa.String(length=32), nullable=True))
    op.add_column('users', sa.Column('status', user_status, nullable=False, server_default='ACTIVE'))
    op.add_column(
        'users', sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
    )
    # The defaults only fill existing rows; the application sets both.
    op.alter_column('users', 'status', server_default=None)
    op.alter_column('users', 'created_at', server_default=None)
    op.create_index(op.f('ix_users_email'), 'users', ['email'], unique=False)
    op.create_unique_constraint('users_auth_subject_key', 'users', ['auth_subject'])

    # --- companies and the people in them ---------------------------------
    op.create_table(
        'organizations',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('kind', organization_kind, nullable=False),
        sa.Column('gstin', sa.String(length=15), nullable=True),
        sa.Column('state_code', sa.String(length=2), nullable=True),
        sa.Column('is_demo', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_table(
        'organization_memberships',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('role', member_role, nullable=False),
        sa.Column('approval_limit_amount', sa.Float(), nullable=True),
        sa.Column('approval_limit_currency', sa.String(length=3), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('organization_id', 'user_id', name='uq_membership_org_user'),
    )
    op.create_index(
        op.f('ix_organization_memberships_organization_id'), 'organization_memberships', ['organization_id']
    )
    op.create_index(op.f('ix_organization_memberships_user_id'), 'organization_memberships', ['user_id'])
    op.create_table(
        'organization_invitations',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('email', sa.String(length=320), nullable=False),
        sa.Column('role', member_role, nullable=False),
        sa.Column('approval_limit_amount', sa.Float(), nullable=True),
        sa.Column('approval_limit_currency', sa.String(length=3), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('invited_by_id', sa.String(length=36), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('accepted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('accepted_by_id', sa.String(length=36), nullable=True),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['accepted_by_id'], ['users.id']),
        sa.ForeignKeyConstraint(['invited_by_id'], ['users.id']),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_hash'),
    )
    op.create_index(
        op.f('ix_organization_invitations_organization_id'), 'organization_invitations', ['organization_id']
    )
    op.create_table(
        'audit_events',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('actor_user_id', sa.String(length=36), nullable=True),
        sa.Column('action', sa.String(length=100), nullable=False),
        sa.Column('entity_type', sa.String(length=50), nullable=False),
        sa.Column('entity_id', sa.String(length=100), nullable=True),
        sa.Column('details', sa.JSON(), nullable=False),
        sa.Column('request_id', sa.String(length=64), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['actor_user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_audit_events_created_at'), 'audit_events', ['created_at'])
    op.create_index(op.f('ix_audit_events_organization_id'), 'audit_events', ['organization_id'])

    # --- the Demo Company and its shared visitor --------------------------
    op.execute(
        sa.text(
            "INSERT INTO organizations (id, name, kind, is_demo, created_at) "
            "VALUES (:org, 'Demo Company', 'BUYER', true, now())"
        ).bindparams(org=DEMO_ORGANIZATION_ID)
    )
    op.execute(
        sa.text(
            "INSERT INTO users (id, name, role, status, created_at) "
            "VALUES (:user, 'Demo User', 'BUYER', 'ACTIVE', now()) ON CONFLICT (id) DO NOTHING"
        ).bindparams(user=DEMO_USER_ID)
    )
    op.execute(
        sa.text(
            "INSERT INTO organization_memberships "
            "(id, organization_id, user_id, role, approval_limit_amount, approval_limit_currency, created_at) "
            "VALUES (:id, :org, :user, 'APPROVER', NULL, 'INR', now())"
        ).bindparams(id=str(uuid.uuid4()), org=DEMO_ORGANIZATION_ID, user=DEMO_USER_ID)
    )

    # --- every business row belongs to a company --------------------------
    for table in COMPANY_TABLES:
        op.add_column(table, sa.Column('organization_id', sa.String(length=36), nullable=True))
        op.execute(sa.text(f'UPDATE {table} SET organization_id = :org').bindparams(org=DEMO_ORGANIZATION_ID))
        op.alter_column(table, 'organization_id', nullable=False)
        op.create_index(op.f(f'ix_{table}_organization_id'), table, ['organization_id'])
        op.create_foreign_key(_org_fk_name(table), table, 'organizations', ['organization_id'], ['id'])

    for table, column, constraint in PER_COMPANY_NUMBERS:
        op.drop_index(op.f(f'ix_{table}_{column}'), table_name=table)
        op.create_index(op.f(f'ix_{table}_{column}'), table, [column], unique=False)
        op.create_unique_constraint(constraint, table, ['organization_id', column])

    op.drop_constraint('procurement_approvals_idempotency_key_key', 'procurement_approvals', type_='unique')
    op.create_unique_constraint(
        'uq_procurement_approvals_org_idempotency_key', 'procurement_approvals', ['organization_id', 'idempotency_key']
    )

    # --- who approved, who started each AI run ----------------------------
    op.execute(
        'UPDATE procurement_approvals SET approved_by_id = NULL '
        'WHERE approved_by_id IS NOT NULL AND approved_by_id NOT IN (SELECT id FROM users)'
    )
    op.create_foreign_key(
        'fk_procurement_approvals_approved_by_id_users', 'procurement_approvals', 'users', ['approved_by_id'], ['id']
    )
    op.add_column('ai_runs', sa.Column('triggered_by_id', sa.String(length=36), nullable=True))
    op.create_foreign_key('fk_ai_runs_triggered_by_id_users', 'ai_runs', 'users', ['triggered_by_id'], ['id'])

    # --- the restricted role and row-level security -----------------------
    # The connecting role must be able to switch to it with SET ROLE. On
    # Postgres 16+ that needs the SET option, which a role that only
    # administers another (as its creator does) lacks until granted.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
                CREATE ROLE {APP_ROLE} NOLOGIN;
            END IF;
            BEGIN
                EXECUTE format('GRANT {APP_ROLE} TO %I', current_user);
            EXCEPTION WHEN insufficient_privilege THEN
                NULL;  -- checked just below
            END;
            IF NOT pg_has_role(
                current_user,
                '{APP_ROLE}',
                CASE WHEN current_setting('server_version_num')::int >= 160000 THEN 'SET' ELSE 'MEMBER' END
            ) THEN
                RAISE EXCEPTION 'Role % cannot switch to {APP_ROLE}. As a superuser, run: GRANT {APP_ROLE} TO %;',
                    current_user, current_user;
            END IF;
        END
        $$
        """
    )
    op.execute(f'GRANT USAGE ON SCHEMA public TO {APP_ROLE}')
    op.execute(f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE}')
    op.execute(f'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE}')
    # Tables added by later migrations get the same privileges.
    op.execute(f'ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP_ROLE}')
    op.execute(f'ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {APP_ROLE}')

    for table in RLS_TABLES:
        op.execute(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
        op.execute(
            f"CREATE POLICY company_isolation ON {table} "
            f"USING (organization_id = current_setting('app.organization_id', true)) "
            f"WITH CHECK (organization_id = current_setting('app.organization_id', true))"
        )


def downgrade() -> None:
    for table in RLS_TABLES:
        op.execute(f'DROP POLICY IF EXISTS company_isolation ON {table}')
        op.execute(f'ALTER TABLE {table} DISABLE ROW LEVEL SECURITY')

    op.execute(f'ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE USAGE, SELECT ON SEQUENCES FROM {APP_ROLE}')
    op.execute(
        f'ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM {APP_ROLE}'
    )
    op.execute(f'REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {APP_ROLE}')
    op.execute(f'REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {APP_ROLE}')
    op.execute(f'REVOKE USAGE ON SCHEMA public FROM {APP_ROLE}')

    op.drop_constraint('fk_ai_runs_triggered_by_id_users', 'ai_runs', type_='foreignkey')
    op.drop_column('ai_runs', 'triggered_by_id')
    op.drop_constraint('fk_procurement_approvals_approved_by_id_users', 'procurement_approvals', type_='foreignkey')

    # Fails if two companies use the same number, which is the point: the
    # old schema can't hold that data.
    op.drop_constraint('uq_procurement_approvals_org_idempotency_key', 'procurement_approvals', type_='unique')
    op.create_unique_constraint(
        'procurement_approvals_idempotency_key_key', 'procurement_approvals', ['idempotency_key']
    )
    for table, column, constraint in PER_COMPANY_NUMBERS:
        op.drop_constraint(constraint, table, type_='unique')
        op.drop_index(op.f(f'ix_{table}_{column}'), table_name=table)
        op.create_index(op.f(f'ix_{table}_{column}'), table, [column], unique=True)

    for table in COMPANY_TABLES:
        # Also drops the column's index and foreign key.
        op.drop_column(table, 'organization_id')

    op.drop_table('audit_events')
    op.drop_table('organization_invitations')
    op.drop_table('organization_memberships')
    op.drop_table('organizations')

    op.execute(sa.text('DELETE FROM users WHERE id = :user').bindparams(user=DEMO_USER_ID))
    op.drop_constraint('users_auth_subject_key', 'users', type_='unique')
    op.drop_index(op.f('ix_users_email'), table_name='users')
    for column in ('created_at', 'status', 'phone', 'email', 'auth_subject'):
        op.drop_column('users', column)

    bind = op.get_bind()
    for enum in reversed(ENUMS):
        enum.drop(bind, checkfirst=True)
