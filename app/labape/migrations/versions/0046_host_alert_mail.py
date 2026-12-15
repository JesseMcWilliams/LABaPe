"""A host's own mail can go to another stack's Mailpit (for example a Director's).

Revision ID: 0046_host_alert_mail
Revises: 0045_container_samples
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0046_host_alert_mail"
down_revision = "0045_container_samples"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "alert_mail" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("kvm_hosts")}:
        op.add_column("kvm_hosts", sa.Column("alert_mail", sa.String(255), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("kvm_hosts", "alert_mail")
