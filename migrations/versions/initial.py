from alembic import op

revision = "001"
down_revision = None


def upgrade():
    op.execute("""
 create table users(
 id text primary key default gen_random_uuid()::text, role text not null check(role in ('CUSTOMER','RESTAURANT','RIDER','ADMIN')),
 email text unique, password text, lat float8,lng float8, enabled boolean default true);
 create table slots(rider_id text references users,slot int check(slot>0),primary key(rider_id,slot));
 create table orders(
 id text primary key default gen_random_uuid()::text,customer_id text not null references users,
 restaurant_id text not null references users,rider_id text references users,
 total bigint not null check(total>0), delivery jsonb,items jsonb,
 status text not null default 'PLACED' check(status in ('PLACED','ACCEPTED','READY','PICKED_UP','DELIVERED','CANCELLED')),
 payment_status text not null default 'PENDING',
 created_at timestamptz default now(),updated_at timestamptz default now(),
 ready_at timestamptz,assigned_at timestamptz,
 client_key text,fingerprint text,unique(customer_id,client_key),
 check(status in ('PLACED','CANCELLED') or payment_status='PAID'),
 check(status not in ('PICKED_UP','DELIVERED') or rider_id is not null));
 create index restaurant_orders on orders(restaurant_id);
 create index rider_orders on orders(rider_id);
 create index pending on orders(status,ready_at);
 create table history(order_id text references orders,previous text,status text,actor text references users,role text,reason text,stamp timestamptz default clock_timestamp());
 create index timeline on history(order_id,stamp);
 create table payments(id text primary key,order_id text references orders,amount bigint,event text,stamp timestamptz default now());
 create index receipts on payments(order_id);
 create table offers(id text primary key default gen_random_uuid()::text,order_id text not null references orders,
 rider_id text not null,slot int not null,foreign key(rider_id,slot) references slots,
 status text not null default 'PENDING' check(status in ('PENDING','ACCEPTED','EXPIRED','REJECTED','CANCELLED','COMPLETED')),
 expires timestamptz not null,created_at timestamptz default clock_timestamp());
 create unique index single_order on offers(order_id) where status in ('PENDING','ACCEPTED');
 create unique index single_slot on offers(rider_id,slot) where status in ('PENDING','ACCEPTED');
 create index deadline on offers(expires) where status='PENDING';
 create index attempts on offers(order_id,created_at);
 create table outbox(id bigint generated always as identity primary key,order_id text references orders,event text,stamp timestamptz default clock_timestamp(),due timestamptz default clock_timestamp(),sent timestamptz,done timestamptz,attempt int default 0,dead boolean default false);
 create index scheduled on outbox(due) where done is null and not dead;
 create table support(order_id text references orders,delay text,tools jsonb,stamp timestamptz default now());
 """)


def downgrade():
    op.execute("drop table support,outbox,offers,payments,history,orders,slots,users")
