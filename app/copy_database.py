"""One-time, verified PostgreSQL copy for the single-instance Render demo."""
import os
import time

import psycopg
import redis

TABLES = ("users", "slots", "orders", "history", "payments", "offers", "outbox", "support")


def transfer(source, target):
    with source.cursor() as src, target.cursor() as dst:
        for cur in (src, dst):
            cur.execute("set local time zone 'UTC'")
            # Use round-trip float output for coordinates on both providers.
            cur.execute("set local extra_float_digits=3")
            cur.execute("set local datestyle='ISO, MDY'")
            cur.execute("set local lock_timeout='10s'")
            cur.execute("select version_num from alembic_version")
            if cur.fetchall() != [("002",)]:
                raise RuntimeError("Expected migration 002 on both databases")
        src.execute("lock table " + ",".join(TABLES) + " in share mode")
        dst.execute("lock table " + ",".join(TABLES) + " in access exclusive mode")
        # Older picked-up trips have no pending offer timer. Preserve their
        # existing assignment and state without simulating a delivery.
        src.execute("""select count(*) from orders where status='READY' or
                    (status='PICKED_UP' and updated_at > now()-interval '1 hour')""")
        if src.fetchone()[0]:
            raise RuntimeError("Finish active deliveries before copying")
        counts = {}
        for table in TABLES:
            dst.execute(f"select exists(select 1 from {table})")
            if dst.fetchone()[0]:
                raise RuntimeError("Destination already contains data")
            with src.copy(f"copy {table} to stdout") as reader:
                with dst.copy(f"copy {table} from stdin") as writer:
                    for block in reader:
                        writer.write(block)
            # Compare every value including duplicate rows without logging private data.
            query = f"select * from {table}"
            src.execute(query)
            dst.execute(query)
            rows = sorted(src.fetchall(), key=repr)
            copied = sorted(dst.fetchall(), key=repr)
            if rows != copied:
                raise RuntimeError(f"Verification failed for {table}: {len(rows)} vs {len(copied)} rows")
            counts[table] = len(rows)
        dst.execute("""select setval(pg_get_serial_sequence('outbox','id'),
                    coalesce(max(id),1),count(*)>0) from outbox""")
        dst.execute("create table migration_receipt (completed_at timestamptz default now())")
        dst.execute("insert into migration_receipt default values")
        print("Verified row counts", counts)


def migrate(old_url, new_url):
    with psycopg.connect(new_url, connect_timeout=15) as target:
        if target.execute("select current_schema()").fetchone() != ("tomato",):
            raise RuntimeError("Expected private tomato schema")
        if target.execute("select to_regclass('migration_receipt')").fetchone()[0]:
            return
        cache = redis.Redis.from_url(os.environ["REDIS_URL"])
        cache.set("tomato:cutover", "1", ex=300)
        try:
            time.sleep(5)
            with psycopg.connect(old_url, connect_timeout=10) as source:
                transfer(source, target)
                target.commit()
        except Exception:
            cache.delete("tomato:cutover")
            raise
