"""Store subscription delivery routes separately from identities.

修订 ID: 67a940ec2f31
父修订: 14ab5b50ede5
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "67a940ec2f31"
down_revision: str | Sequence[str] | None = "14ab5b50ede5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade(name: str = "") -> None:
    if name:
        return
    op.add_column(
        "subscription",
        sa.Column("route", postgresql.JSONB(none_as_null=True), nullable=True),
    )


def downgrade(name: str = "") -> None:
    if name:
        return
    op.drop_column("subscription", "route")
