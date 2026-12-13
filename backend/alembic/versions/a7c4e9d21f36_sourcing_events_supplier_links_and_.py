"""Sourcing events, supplier contacts and links, GST fields, attachments, consents

Adds:
- sourcing_events: one per requisition, the parent of its RFQs, quotes and
  (later) purchase order. Every existing requisition gets one, and its
  existing RFQs, quotes and purchase orders are linked to it;
- supplier_contacts: who at each supplier receives RFQs, and how the buyer
  obtained their details;
- rfq_links: suppliers' private quote links (only the token's hash);
- attachments and consents;
- GST fields: suppliers.gstin and state_code, requisitions.delivery_state_code,
  and on quotes the HSN code, supplier GSTIN and state, and place of supply;
- requisitions.drawing_required, notes and created_by_id; rfqs.notes,
  created_by_id and idempotency_key; RFQ recipients' delivery, opened and
  declined details; quotes submitted through a link, remarks, checks and
  review;
- the DECLINED value on rfqrecipientstatus.

Every new table belongs to a company and gets the same row-level security
policy as migration f3a9c1d27b80.

Postgres can't remove a value from an enum, so the downgrade turns DECLINED
recipients back into NO_RESPONSE and leaves the value in the type.

Revision ID: a7c4e9d21f36
Revises: f3a9c1d27b80
Create Date: 2026-12-14 10:12:00

"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a7c4e9d21f36'
down_revision: str | None = 'f3a9c1d27b80'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = 'procurenix_app'
NEW_TABLES = ('supplier_contacts', 'sourcing_events', 'rfq_links', 'attachments', 'consents')
# Tables that point at sourcing_events, filled from their requisition.
LINKED_TO_SOURCING_EVENT = ('rfqs', 'quotes', 'purchase_orders')

contact_source = postgresql.ENUM('ADDED_BY_BUYER', 'IMPORTED', name='contactsource', create_type=False)
quote_source = postgresql.ENUM('DOCUMENT', 'SUPPLIER_LINK', name='quotesource', create_type=False)


def _company_column() -> sa.Column:
    return sa.Column('organization_id', sa.String(length=36), nullable=False)


def _company_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=f'fk_{table}_organization_id_organizations')


def upgrade() -> None:
    bind = op.get_bind()
    contact_source.create(bind, checkfirst=True)
    quote_source.create(bind, checkfirst=True)
    op.execute("ALTER TYPE rfqrecipientstatus ADD VALUE IF NOT EXISTS 'DECLINED'")

    # --- new tables -------------------------------------------------------
    op.create_table(
        'supplier_contacts',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('supplier_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('email', sa.String(length=320), nullable=True),
        sa.Column('phone', sa.String(length=20), nullable=True),
        sa.Column('is_primary', sa.Boolean(), nullable=False),
        sa.Column('obtained_via', contact_source, nullable=False),
        sa.Column('obtained_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        _company_column(),
        sa.CheckConstraint('email IS NOT NULL OR phone IS NOT NULL', name='ck_supplier_contacts_email_or_phone'),
        _company_fk('supplier_contacts'),
        sa.ForeignKeyConstraint(['supplier_id'], ['suppliers.id'], name='fk_supplier_contacts_supplier_id_suppliers'),
        sa.PrimaryKeyConstraint('id', name='supplier_contacts_pkey'),
    )
    op.create_index('ix_supplier_contacts_organization_id', 'supplier_contacts', ['organization_id'])
    op.create_index('ix_supplier_contacts_supplier_id', 'supplier_contacts', ['supplier_id'])

    op.create_table(
        'sourcing_events',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('requisition_id', sa.String(length=36), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('awarded_supplier_id', sa.String(length=36), nullable=True),
        sa.Column('awarded_at', sa.DateTime(timezone=True), nullable=True),
        _company_column(),
        _company_fk('sourcing_events'),
        sa.ForeignKeyConstraint(['requisition_id'], ['requisitions.id'], name='fk_sourcing_events_requisition_id_requisitions'),
        sa.ForeignKeyConstraint(['awarded_supplier_id'], ['suppliers.id'], name='fk_sourcing_events_awarded_supplier_id_suppliers'),
        sa.PrimaryKeyConstraint('id', name='sourcing_events_pkey'),
        sa.UniqueConstraint('requisition_id', name='uq_sourcing_events_requisition_id'),
    )
    op.create_index('ix_sourcing_events_organization_id', 'sourcing_events', ['organization_id'])

    op.create_table(
        'rfq_links',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('recipient_id', sa.String(length=36), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_by_id', sa.String(length=36), nullable=True),
        _company_column(),
        _company_fk('rfq_links'),
        sa.ForeignKeyConstraint(['recipient_id'], ['rfq_recipients.id'], name='fk_rfq_links_recipient_id_rfq_recipients'),
        sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name='fk_rfq_links_created_by_id_users'),
        sa.PrimaryKeyConstraint('id', name='rfq_links_pkey'),
        sa.UniqueConstraint('token_hash', name='rfq_links_token_hash_key'),
    )
    op.create_index('ix_rfq_links_organization_id', 'rfq_links', ['organization_id'])
    op.create_index('ix_rfq_links_recipient_id', 'rfq_links', ['recipient_id'])

    op.create_table(
        'attachments',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('entity_type', sa.String(length=30), nullable=False),
        sa.Column('entity_id', sa.String(length=36), nullable=False),
        sa.Column('storage_key', sa.String(length=300), nullable=False),
        sa.Column('file_name', sa.String(length=255), nullable=False),
        sa.Column('content_type', sa.String(length=100), nullable=False),
        sa.Column('size_bytes', sa.Integer(), nullable=False),
        sa.Column('uploaded_via', sa.String(length=20), nullable=False),
        sa.Column('uploaded_by_id', sa.String(length=36), nullable=True),
        sa.Column('rfq_recipient_id', sa.String(length=36), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        _company_column(),
        _company_fk('attachments'),
        sa.ForeignKeyConstraint(['uploaded_by_id'], ['users.id'], name='fk_attachments_uploaded_by_id_users'),
        sa.ForeignKeyConstraint(['rfq_recipient_id'], ['rfq_recipients.id'], name='fk_attachments_rfq_recipient_id_rfq_recipients'),
        sa.PrimaryKeyConstraint('id', name='attachments_pkey'),
        sa.UniqueConstraint('storage_key', name='attachments_storage_key_key'),
    )
    op.create_index('ix_attachments_entity', 'attachments', ['entity_type', 'entity_id'])
    op.create_index('ix_attachments_organization_id', 'attachments', ['organization_id'])
    op.create_index('ix_attachments_rfq_recipient_id', 'attachments', ['rfq_recipient_id'])

    op.create_table(
        'consents',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('rfq_recipient_id', sa.String(length=36), nullable=True),
        sa.Column('subject_name', sa.String(length=200), nullable=False),
        sa.Column('subject_email', sa.String(length=320), nullable=True),
        sa.Column('purpose', sa.String(length=300), nullable=False),
        sa.Column('notice_version', sa.String(length=30), nullable=False),
        sa.Column('notice_text', sa.Text(), nullable=False),
        sa.Column('accepted_at', sa.DateTime(timezone=True), nullable=False),
        _company_column(),
        _company_fk('consents'),
        sa.ForeignKeyConstraint(['rfq_recipient_id'], ['rfq_recipients.id'], name='fk_consents_rfq_recipient_id_rfq_recipients'),
        sa.PrimaryKeyConstraint('id', name='consents_pkey'),
    )
    op.create_index('ix_consents_organization_id', 'consents', ['organization_id'])
    op.create_index('ix_consents_rfq_recipient_id', 'consents', ['rfq_recipient_id'])

    # --- new columns on existing tables -----------------------------------
    op.add_column('suppliers', sa.Column('gstin', sa.String(length=15), nullable=True))
    op.add_column('suppliers', sa.Column('state_code', sa.String(length=2), nullable=True))

    op.add_column('requisitions', sa.Column('drawing_required', sa.Boolean(), server_default=sa.true(), nullable=False))
    op.alter_column('requisitions', 'drawing_required', server_default=None)
    op.add_column('requisitions', sa.Column('delivery_state_code', sa.String(length=2), nullable=True))
    op.add_column('requisitions', sa.Column('notes', sa.Text(), nullable=True))
    op.add_column('requisitions', sa.Column('created_by_id', sa.String(length=36), nullable=True))
    op.create_foreign_key('fk_requisitions_created_by_id_users', 'requisitions', 'users', ['created_by_id'], ['id'])

    op.add_column('rfqs', sa.Column('sourcing_event_id', sa.String(length=36), nullable=True))
    op.add_column('rfqs', sa.Column('notes', sa.Text(), nullable=True))
    op.add_column('rfqs', sa.Column('created_by_id', sa.String(length=36), nullable=True))
    op.add_column('rfqs', sa.Column('idempotency_key', sa.String(length=100), nullable=True))
    op.create_foreign_key('fk_rfqs_created_by_id_users', 'rfqs', 'users', ['created_by_id'], ['id'])
    op.create_unique_constraint('uq_rfqs_org_idempotency_key', 'rfqs', ['organization_id', 'idempotency_key'])

    op.add_column('rfq_recipients', sa.Column('contact_id', sa.String(length=36), nullable=True))
    op.add_column('rfq_recipients', sa.Column('delivery_channel', sa.String(length=20), nullable=True))
    op.add_column('rfq_recipients', sa.Column('delivery_status', sa.String(length=20), nullable=True))
    op.add_column('rfq_recipients', sa.Column('delivery_error', sa.String(length=300), nullable=True))
    op.add_column('rfq_recipients', sa.Column('opened_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('rfq_recipients', sa.Column('declined_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('rfq_recipients', sa.Column('decline_reason', sa.Text(), nullable=True))
    op.add_column('rfq_recipients', sa.Column('last_reminded_at', sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(
        'fk_rfq_recipients_contact_id_supplier_contacts', 'rfq_recipients', 'supplier_contacts', ['contact_id'], ['id']
    )

    op.add_column('quotes', sa.Column('sourcing_event_id', sa.String(length=36), nullable=True))
    op.add_column('quotes', sa.Column('rfq_recipient_id', sa.String(length=36), nullable=True))
    op.add_column('quotes', sa.Column('submitted_via', quote_source, server_default='DOCUMENT', nullable=False))
    op.alter_column('quotes', 'submitted_via', server_default=None)
    op.add_column('quotes', sa.Column('submitted_by_name', sa.String(length=200), nullable=True))
    op.add_column('quotes', sa.Column('hsn_code', sa.String(length=8), nullable=True))
    op.add_column('quotes', sa.Column('supplier_gstin', sa.String(length=15), nullable=True))
    op.add_column('quotes', sa.Column('supplier_state_code', sa.String(length=2), nullable=True))
    op.add_column('quotes', sa.Column('delivery_state_code', sa.String(length=2), nullable=True))
    op.add_column('quotes', sa.Column('remarks', sa.Text(), nullable=True))
    op.add_column('quotes', sa.Column('checks', sa.JSON(), server_default='[]', nullable=False))
    op.alter_column('quotes', 'checks', server_default=None)
    op.add_column('quotes', sa.Column('reviewed_by_id', sa.String(length=36), nullable=True))
    op.add_column('quotes', sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(
        'fk_quotes_rfq_recipient_id_rfq_recipients', 'quotes', 'rfq_recipients', ['rfq_recipient_id'], ['id']
    )
    op.create_foreign_key('fk_quotes_reviewed_by_id_users', 'quotes', 'users', ['reviewed_by_id'], ['id'])

    op.add_column('purchase_orders', sa.Column('sourcing_event_id', sa.String(length=36), nullable=True))

    # --- one sourcing event per existing requisition, and the links to it --
    op.execute(
        """
        INSERT INTO sourcing_events (id, organization_id, requisition_id, created_at)
        SELECT gen_random_uuid()::text, organization_id, id, created_at FROM requisitions
        """
    )
    for table in LINKED_TO_SOURCING_EVENT:
        op.execute(
            f"""
            UPDATE {table} AS t SET sourcing_event_id = e.id
            FROM sourcing_events AS e WHERE e.requisition_id = t.requisition_id
            """
        )
        op.create_index(f'ix_{table}_sourcing_event_id', table, ['sourcing_event_id'])
        op.create_foreign_key(
            f'fk_{table}_sourcing_event_id_sourcing_events', table, 'sourcing_events', ['sourcing_event_id'], ['id']
        )

    # --- row-level security on the new tables -----------------------------
    for table in NEW_TABLES:
        op.execute(f'GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {APP_ROLE}')
        op.execute(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
        op.execute(
            f"CREATE POLICY company_isolation ON {table} "
            f"USING (organization_id = current_setting('app.organization_id', true)) "
            f"WITH CHECK (organization_id = current_setting('app.organization_id', true))"
        )


def downgrade() -> None:
    for table in NEW_TABLES:
        op.execute(f'DROP POLICY IF EXISTS company_isolation ON {table}')

    for table in reversed(LINKED_TO_SOURCING_EVENT):
        op.drop_constraint(f'fk_{table}_sourcing_event_id_sourcing_events', table, type_='foreignkey')
        op.drop_index(f'ix_{table}_sourcing_event_id', table_name=table)
    op.drop_column('purchase_orders', 'sourcing_event_id')

    op.drop_constraint('fk_quotes_reviewed_by_id_users', 'quotes', type_='foreignkey')
    op.drop_constraint('fk_quotes_rfq_recipient_id_rfq_recipients', 'quotes', type_='foreignkey')
    for column in (
        'reviewed_at', 'reviewed_by_id', 'checks', 'remarks', 'delivery_state_code', 'supplier_state_code',
        'supplier_gstin', 'hsn_code', 'submitted_by_name', 'submitted_via', 'rfq_recipient_id', 'sourcing_event_id',
    ):
        op.drop_column('quotes', column)

    op.drop_constraint('fk_rfq_recipients_contact_id_supplier_contacts', 'rfq_recipients', type_='foreignkey')
    op.execute("UPDATE rfq_recipients SET status = 'NO_RESPONSE' WHERE status = 'DECLINED'")
    for column in (
        'last_reminded_at', 'decline_reason', 'declined_at', 'opened_at', 'delivery_error', 'delivery_status',
        'delivery_channel', 'contact_id',
    ):
        op.drop_column('rfq_recipients', column)

    op.drop_constraint('uq_rfqs_org_idempotency_key', 'rfqs', type_='unique')
    op.drop_constraint('fk_rfqs_created_by_id_users', 'rfqs', type_='foreignkey')
    for column in ('idempotency_key', 'created_by_id', 'notes', 'sourcing_event_id'):
        op.drop_column('rfqs', column)

    op.drop_constraint('fk_requisitions_created_by_id_users', 'requisitions', type_='foreignkey')
    for column in ('created_by_id', 'notes', 'delivery_state_code', 'drawing_required'):
        op.drop_column('requisitions', column)

    op.drop_column('suppliers', 'state_code')
    op.drop_column('suppliers', 'gstin')

    op.drop_table('consents')
    op.drop_table('attachments')
    op.drop_table('rfq_links')
    op.drop_table('sourcing_events')
    op.drop_table('supplier_contacts')

    bind = op.get_bind()
    quote_source.drop(bind, checkfirst=True)
    contact_source.drop(bind, checkfirst=True)
