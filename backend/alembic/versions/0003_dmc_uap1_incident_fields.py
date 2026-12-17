"""dmc uap1 incident fields

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-16 18:00:00.000000

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = '0003'
down_revision: str | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('tickets', sa.Column('incident_start_datetime', sa.DateTime(timezone=True), nullable=True))
    op.add_column('tickets', sa.Column('machine_id', sa.String(length=50), nullable=True))
    op.add_column('tickets', sa.Column('mold_id', sa.String(length=50), nullable=True))
    op.add_column('tickets', sa.Column('references_to_declare', sa.JSON(), nullable=True))
    op.add_column('tickets', sa.Column('incident_type', sa.String(length=40), nullable=True))
    op.add_column('tickets', sa.Column('error_message', sa.Text(), nullable=True))
    op.add_column('tickets', sa.Column('uap', sa.String(length=20), nullable=True))
    op.add_column('tickets', sa.Column('source', sa.String(length=30), nullable=False, server_default='APPLICATION'))
    op.add_column('tickets', sa.Column('declaration_completeness', sa.String(length=30), nullable=False, server_default='COMPLETE'))
    op.add_column('tickets', sa.Column('email_subject', sa.String(length=500), nullable=True))
    op.add_column('tickets', sa.Column('email_sender', sa.String(length=320), nullable=True))
    op.add_column('tickets', sa.Column('email_received_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('tickets', sa.Column('email_message_id', sa.String(length=255), nullable=True))
    op.add_column('tickets', sa.Column('email_body', sa.Text(), nullable=True))
    op.add_column('tickets', sa.Column('root_cause', sa.Text(), nullable=True))
    op.add_column('tickets', sa.Column('corrective_action', sa.Text(), nullable=True))
    op.add_column('tickets', sa.Column('production_restart_confirmed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('tickets', sa.Column('production_validation_status', sa.String(length=30), nullable=False, server_default='NOT_READY'))
    op.add_column('tickets', sa.Column('production_validation_comment', sa.Text(), nullable=True))
    op.add_column('tickets', sa.Column('final_resolution_confirmed_at', sa.DateTime(timezone=True), nullable=True))

    op.create_index('ix_tickets_machine_id', 'tickets', ['machine_id'], unique=False)
    op.create_index('ix_tickets_mold_id', 'tickets', ['mold_id'], unique=False)
    op.create_index('ix_tickets_incident_start_datetime', 'tickets', ['incident_start_datetime'], unique=False)
    op.create_index('ix_tickets_incident_type', 'tickets', ['incident_type'], unique=False)
    op.create_index('ix_tickets_uap', 'tickets', ['uap'], unique=False)
    op.create_index('ix_tickets_source', 'tickets', ['source'], unique=False)
    op.create_index('ix_tickets_declaration_completeness', 'tickets', ['declaration_completeness'], unique=False)
    op.create_index('ix_tickets_production_validation_status', 'tickets', ['production_validation_status'], unique=False)
    op.create_index('ix_tickets_email_message_id', 'tickets', ['email_message_id'], unique=True, postgresql_where=sa.text('email_message_id IS NOT NULL'))


def downgrade() -> None:
    op.drop_index('ix_tickets_email_message_id', table_name='tickets')
    op.drop_index('ix_tickets_production_validation_status', table_name='tickets')
    op.drop_index('ix_tickets_declaration_completeness', table_name='tickets')
    op.drop_index('ix_tickets_source', table_name='tickets')
    op.drop_index('ix_tickets_uap', table_name='tickets')
    op.drop_index('ix_tickets_incident_type', table_name='tickets')
    op.drop_index('ix_tickets_incident_start_datetime', table_name='tickets')
    op.drop_index('ix_tickets_mold_id', table_name='tickets')
    op.drop_index('ix_tickets_machine_id', table_name='tickets')

    op.drop_column('tickets', 'final_resolution_confirmed_at')
    op.drop_column('tickets', 'production_validation_comment')
    op.drop_column('tickets', 'production_validation_status')
    op.drop_column('tickets', 'production_restart_confirmed_at')
    op.drop_column('tickets', 'corrective_action')
    op.drop_column('tickets', 'root_cause')
    op.drop_column('tickets', 'email_body')
    op.drop_column('tickets', 'email_message_id')
    op.drop_column('tickets', 'email_received_at')
    op.drop_column('tickets', 'email_sender')
    op.drop_column('tickets', 'email_subject')
    op.drop_column('tickets', 'declaration_completeness')
    op.drop_column('tickets', 'source')
    op.drop_column('tickets', 'uap')
    op.drop_column('tickets', 'error_message')
    op.drop_column('tickets', 'incident_type')
    op.drop_column('tickets', 'references_to_declare')
    op.drop_column('tickets', 'mold_id')
    op.drop_column('tickets', 'machine_id')
    op.drop_column('tickets', 'incident_start_datetime')
