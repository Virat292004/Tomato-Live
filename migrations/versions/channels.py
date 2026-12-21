"""Keep pre-existing unmarked data in the sandbox until explicitly classified."""

from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    op.execute("""
        alter table users add column storefront boolean not null default false;
        alter table orders add column storefront boolean not null default false;
        create index orders_channel on orders(storefront,created_at desc,id desc);
        create index users_channel on users(storefront,id);
    """)


def downgrade():
    op.execute("""
        alter table orders drop column storefront;
        alter table users drop column storefront;
    """)
