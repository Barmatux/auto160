"""BCA auction sale end time from parser sync.

Revision ID: 0053_bca_auction_ends_at
Revises: 0052_bca_lot_detail
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0053_bca_auction_ends_at"
down_revision: Union[str, None] = "0052_bca_lot_detail"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("bca_auctions", sa.Column("ends_at", sa.DateTime(), nullable=True))
    op.create_index("ix_bca_auctions_ends_at", "bca_auctions", ["ends_at"])


def downgrade() -> None:
    op.drop_index("ix_bca_auctions_ends_at", table_name="bca_auctions")
    op.drop_column("bca_auctions", "ends_at")