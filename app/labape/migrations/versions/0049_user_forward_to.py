"""A user's mail can be copied to an outside address (Planning_User-Email U3).

Revision ID: 0049_user_forward_to
Revises: 0048_user_email_forward
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0049_user_forward_to"
down_revision = "0048_user_email_forward"
branch_labels = None
depends_on = None


def upgrade() -> None:
    have = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("users")}
    if "forward_to" not in have:
        op.add_column("users", sa.Column("forward_to", sa.String(255), nullable=False, server_default=""))
    if "forward_since" not in have:
        op.add_column("users", sa.Column("forward_since", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "forward_since")
    op.drop_column("users", "forward_to")
