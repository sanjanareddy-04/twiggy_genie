"""Snapshot customer and delivery details and persist QR expiry.

Revision ID: 0006_order_delivery_snapshots
Revises: 0005_gateway_orders
"""
from alembic import op
from sqlalchemy import Column, DateTime, String, Text, inspect

revision = "0006_order_delivery_snapshots"
down_revision = "0005_gateway_orders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    tables = set(inspector.get_table_names())
    if "orders" in tables:
        columns = {column["name"] for column in inspector.get_columns("orders")}
        with op.batch_alter_table("orders") as batch:
            for name, type_ in (("customer_name", String(160)), ("customer_email", String(320)), ("delivery_address", Text()), ("delivery_city", String(80))):
                if name not in columns:
                    batch.add_column(Column(name, type_, nullable=False, server_default=""))
    if "payment_attempts" in tables:
        columns = {column["name"] for column in inspector.get_columns("payment_attempts")}
        if "provider_expires_at" not in columns:
            with op.batch_alter_table("payment_attempts") as batch:
                batch.add_column(Column("provider_expires_at", DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    if "payment_attempts" in set(inspector.get_table_names()):
        if "provider_expires_at" in {column["name"] for column in inspector.get_columns("payment_attempts")}:
            with op.batch_alter_table("payment_attempts") as batch:
                batch.drop_column("provider_expires_at")
    if "orders" in set(inspector.get_table_names()):
        columns = {column["name"] for column in inspector.get_columns("orders")}
        with op.batch_alter_table("orders") as batch:
            for name in ("customer_name", "customer_email", "delivery_address", "delivery_city"):
                if name in columns:
                    batch.drop_column(name)
