"""Index live dispatch queue entries independently from notification traffic."""
from alembic import op

revision = "003"
down_revision = "002"


def upgrade():
    op.execute("alter table outbox add column failures int not null default 0")
    op.execute("create index outbox_due_active on outbox(due,id) where done is null and not dead")
    op.execute("create index pending_rider on offers(rider_id,expires) where status='PENDING'")


def downgrade():
    op.execute("drop index pending_rider")
    op.execute("drop index outbox_due_active")
    op.execute("alter table outbox drop column failures")
