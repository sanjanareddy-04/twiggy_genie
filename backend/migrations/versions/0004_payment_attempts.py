"""Add card, debit, UPI, and COD payment attempts.

Revision ID: 0004_payment_attempts
Revises: 0003_group_orders
"""
from alembic import op
from sqlalchemy import inspect

from app.database import Base
from app import models  # noqa: F401

revision = "0004_payment_attempts"
down_revision = "0003_group_orders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    if "payment_attempts" in set(inspector.get_table_names()):
        op.drop_table("payment_attempts")
    Base.metadata.tables["payment_attempts"].create(bind=bind)


def downgrade() -> None:
    bind = op.get_bind()
    if "payment_attempts" in set(inspect(bind).get_table_names()):
        op.drop_table("payment_attempts")
