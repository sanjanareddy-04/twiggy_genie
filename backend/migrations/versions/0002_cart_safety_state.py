"""Persist request-level allergy constraints across order confirmation.

Revision ID: 0002_cart_safety_state
Revises: 0001_initial_schema
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0002_cart_safety_state"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    if "carts" in inspector.get_table_names() and "additional_allergens" not in {column["name"] for column in inspector.get_columns("carts")}:
        op.add_column("carts", sa.Column("additional_allergens", sa.Text(), nullable=False, server_default=""))
    if "genie_pending_confirmations" not in inspect(bind).get_table_names():
        from app.models import GeniePendingConfirmation
        GeniePendingConfirmation.__table__.create(bind=bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    if "genie_pending_confirmations" in inspector.get_table_names():
        op.drop_table("genie_pending_confirmations")
    if "carts" in inspector.get_table_names() and "additional_allergens" in {column["name"] for column in inspector.get_columns("carts")}:
        op.drop_column("carts", "additional_allergens")
