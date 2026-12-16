"""A user's address can be set by an admin (kept at sign-in) and forwarded outside by the stack's Mailpit.

Revision ID: 0048_user_email_forward
Revises: 0047_notification_whatsnew
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0048_user_email_forward"
down_revision = "0047_notification_whatsnew"
branch_labels = None
depends_on = None


def upgrade() -> None:
    have = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("users")}
    for name in ("email_locked", "forward_mail"):
        if name not in have:
            op.add_column("users", sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("users", "forward_mail")
    op.drop_column("users", "email_locked")
