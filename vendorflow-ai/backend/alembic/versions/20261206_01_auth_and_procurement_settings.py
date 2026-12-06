from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa


revision = "20261206_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("users"):
        op.create_table(
            "users",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("email", sa.String(length=254), nullable=False),
            sa.Column("full_name", sa.String(length=120), nullable=False),
            sa.Column("password_hash", sa.String(length=256), nullable=False),
            sa.Column("role", sa.String(length=24), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_users_email", "users", ["email"], unique=True)
        inspector = sa.inspect(op.get_bind())
    else:
        existing_columns = {column["name"] for column in inspector.get_columns("users")}
        additions = (
            ("full_name", sa.String(length=120), "Legacy user"),
            ("password_hash", sa.String(length=256), "!disabled!"),
            ("role", sa.String(length=24), "REQUESTER"),
            ("is_active", sa.Boolean(), None),
            ("token_version", sa.Integer(), "0"),
            ("created_at", sa.DateTime(timezone=True), None),
        )
        for name, column_type, default in additions:
            if name in existing_columns:
                continue
            server_default = None
            if default is not None:
                server_default = sa.text(f"'{default}'") if isinstance(default, str) else sa.true()
            elif name == "is_active":
                server_default = sa.true()
            elif name == "created_at":
                timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
                server_default = sa.text(f"'{timestamp}'")
            column = sa.Column(name, column_type, nullable=False, server_default=server_default)
            op.add_column("users", column)

    users_columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("users")}
    if "role" in users_columns:
        op.execute(sa.text("UPDATE users SET role = 'REQUESTER' WHERE role = 'REVIEWER'"))
    user_indexes = {index["name"] for index in sa.inspect(op.get_bind()).get_indexes("users")}
    if "ix_users_email" not in user_indexes:
        op.create_index("ix_users_email", "users", ["email"], unique=True)

    if not sa.inspect(op.get_bind()).has_table("procurement_settings"):
        op.create_table(
            "procurement_settings",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("minimum_supplier_count", sa.Integer(), nullable=False, server_default="2"),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        )


def downgrade() -> None:
    # Keep accounts and configured policy intact; dropping them would destroy user data.
    pass
