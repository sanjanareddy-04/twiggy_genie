"""Create Twiggy + Genie schema.

Revision ID: 0001_initial_schema
Revises:
"""
from alembic import op

from app.database import Base
from app import models  # noqa: F401

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    if "additional_allergens" not in {column["name"] for column in __import__("sqlalchemy").inspect(bind).get_columns("carts")}:
        op.add_column("carts", __import__("sqlalchemy").Column("additional_allergens", __import__("sqlalchemy").Text(), nullable=False, server_default=""))


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
