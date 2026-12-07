"""Persist deterministic quotation risk findings with each analysis."""
from alembic import op
import sqlalchemy as sa


revision = "20261207_04"
down_revision = "20261207_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("recommendations") and "risk_findings" not in {c["name"] for c in inspector.get_columns("recommendations")}:
        op.add_column("recommendations", sa.Column("risk_findings", sa.JSON(), nullable=False, server_default=sa.text("'[]'")))


def downgrade() -> None:
    # Retain historical risk review records if this feature is rolled back.
    pass
