"""Extend supplier profiles into an audited vendor directory.

Revision ID: 20261207_01
Revises: 20261206_01
"""
from alembic import op
import sqlalchemy as sa


revision = "20261207_01"
down_revision = "20261206_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("quotes"):
        quote_columns = {column["name"] for column in inspector.get_columns("quotes")}
        if "vendor_id" not in quote_columns:
            with op.batch_alter_table("quotes") as batch_op:
                batch_op.add_column(sa.Column("vendor_id", sa.Integer(), nullable=True))
                if inspector.has_table("suppliers"):
                    batch_op.create_foreign_key("fk_quotes_vendor_id_suppliers", "suppliers", ["vendor_id"], ["id"])
            op.create_index("ix_quotes_vendor_id", "quotes", ["vendor_id"])
        if "supplier_id" in quote_columns:
            op.execute(sa.text("UPDATE quotes SET vendor_id = supplier_id WHERE vendor_id IS NULL AND supplier_id IS NOT NULL"))
    if inspector.has_table("suppliers"):
        existing = {column["name"] for column in inspector.get_columns("suppliers")}
        columns = (
            ("address", sa.Text(), "''"),
            ("tax_identifier", sa.String(32), "''"),
            ("category", sa.String(80), "'General'"),
            ("is_active", sa.Boolean(), "TRUE"),
        )
        for name, column_type, default in columns:
            if name not in existing:
                op.add_column("suppliers", sa.Column(name, column_type, nullable=False, server_default=sa.text(default)))
    if sa.inspect(op.get_bind()).has_table("suppliers") and not sa.inspect(op.get_bind()).has_table("supplier_audit_events"):
        op.create_table(
            "supplier_audit_events",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("supplier_id", sa.Integer(), sa.ForeignKey("suppliers.id"), nullable=False),
            sa.Column("actor", sa.String(120), nullable=False),
            sa.Column("event_type", sa.String(80), nullable=False),
            sa.Column("details", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        )
        op.create_index("ix_supplier_audit_events_supplier_id", "supplier_audit_events", ["supplier_id"])


def downgrade() -> None:
    # Preserve vendor data and audit history on downgrade.
    pass
