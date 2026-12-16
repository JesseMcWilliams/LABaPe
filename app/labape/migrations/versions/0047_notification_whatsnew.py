"""A notification rule can send the upgrade notes ("what's new") after an update.

Revision ID: 0047_notification_whatsnew
Revises: 0046_host_alert_mail
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0047_notification_whatsnew"
down_revision = "0046_host_alert_mail"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "send_whatsnew" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("notification_rules")}:
        op.add_column("notification_rules", sa.Column("send_whatsnew", sa.Boolean, nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("notification_rules", "send_whatsnew")
