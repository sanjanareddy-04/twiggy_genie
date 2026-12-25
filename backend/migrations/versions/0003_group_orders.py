"""Create shareable group ordering tables.

Revision ID: 0003_group_orders
Revises: 0002_cart_safety_state
"""
from alembic import op
from sqlalchemy import inspect

from app.database import Base
from app import models  # noqa: F401

revision = "0003_group_orders"
down_revision = "0002_cart_safety_state"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing = set(inspector.get_table_names())
    for table in ("group_orders", "group_members", "group_cart_items"):
        if table not in existing:
            Base.metadata.tables[table].create(bind=bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    for table in ("group_cart_items", "group_members", "group_orders"):
        if table in inspector.get_table_names():
            op.drop_table(table)
