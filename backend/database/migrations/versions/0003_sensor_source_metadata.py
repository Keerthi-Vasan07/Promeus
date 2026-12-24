"""Snapshot non-secret acquisition configuration on each sensor event."""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.add_column("sensor_events", sa.Column("source_metadata", sa.JSON(), nullable=True))

def downgrade() -> None:
    op.drop_column("sensor_events", "source_metadata")
