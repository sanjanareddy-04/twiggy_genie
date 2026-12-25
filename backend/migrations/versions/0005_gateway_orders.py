"""Replace simulated payment fields and add order payment status.

Revision ID: 0005_gateway_orders
Revises: 0004_payment_attempts
"""
from alembic import op
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text, inspect

revision = "0005_gateway_orders"
down_revision = "0004_payment_attempts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    tables = set(inspector.get_table_names())
    if "orders" in tables:
        columns = {column["name"] for column in inspector.get_columns("orders")}
        with op.batch_alter_table("orders") as batch:
            if "payment_method" not in columns:
                batch.add_column(Column("payment_method", String(20), nullable=False, server_default="COD"))
            if "payment_status" not in columns:
                batch.add_column(Column("payment_status", String(24), nullable=False, server_default="PENDING"))
            for name, type_ in (("customer_name", String(160)), ("customer_email", String(320)), ("delivery_address", Text()), ("delivery_city", String(80))):
                if name not in columns:
                    batch.add_column(Column(name, type_, nullable=False, server_default=""))
    if "payment_attempts" not in tables:
        return
    columns = {column["name"] for column in inspector.get_columns("payment_attempts")}
    with op.batch_alter_table("payment_attempts") as batch:
        additions = [
            Column("address_id", Integer, ForeignKey("addresses.id", name="fk_payment_attempts_address_id_addresses"), nullable=True),
            Column("provider_order_id", String(64), nullable=True),
            Column("provider_payment_id", String(64), nullable=True),
            Column("provider_qr_id", String(64), nullable=True),
            Column("provider_qr_url", Text, nullable=True),
            Column("provider_expires_at", DateTime(timezone=True), nullable=True),
            Column("order_public_id", String(36), nullable=True),
            Column("amount_paise", Integer, nullable=False, server_default="0"),
            Column("additional_approval", Boolean, nullable=False, server_default="0"),
            Column("failure_reason", Text, nullable=True),
            Column("refund_id", String(64), nullable=True),
            Column("refund_status", String(24), nullable=True),
        ]
        for column in additions:
            if column.name not in columns:
                batch.add_column(column)
        for name in ("cardholder_name", "card_last4", "card_expiry", "upi_id", "qr_payload", "otp_hash", "otp_expires_at", "otp_attempts"):
            if name in columns:
                batch.drop_column(name)
    index_names = {index["name"] for index in inspect(bind).get_indexes("payment_attempts")}
    for column, index_name in (
        ("provider_order_id", "uq_payment_attempts_provider_order_id"),
        ("provider_payment_id", "uq_payment_attempts_provider_payment_id"),
        ("provider_qr_id", "uq_payment_attempts_provider_qr_id"),
        ("order_public_id", "uq_payment_attempts_order_public_id"),
    ):
        if index_name not in index_names:
            op.create_index(index_name, "payment_attempts", [column], unique=True)


def downgrade() -> None:
    raise RuntimeError("Payment gateway migration is intentionally irreversible: simulated card/OTP data is not restored")
