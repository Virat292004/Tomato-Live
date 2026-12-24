"""Single-instance Render evaluation stack. Stop the instance if any child exits."""
import os
import signal
import subprocess
import time

env = os.environ
source_url = env["DATABASE_URL"]
if env.get("TOMATO_DATABASE_URL"):
    env["DATABASE_URL"] = env["TOMATO_DATABASE_URL"]
    env["DB_POOL_SIZE"] = "4"
    env["DB_OVERFLOW"] = "2"
    env["DB_POLL_SECONDS"] = "1"
env["DATABASE_URL"] = env["DATABASE_URL"].replace("postgresql://", "postgresql+psycopg://", 1)
env["CELERY_BROKER_URL"] = env["REDIS_URL"]
subprocess.run(["alembic", "upgrade", "head"], check=True)
if env.get("COPY_TOMATO_DB") == "1":
    from app.copy_database import migrate

    migrate(source_url, env["TOMATO_DATABASE_URL"])
if env.get("BOOTSTRAP_ADMIN_HASH"):
    subprocess.run(["python", "-m", "app.create_admin", "--from-hash"], check=True)
    env.pop("BOOTSTRAP_ADMIN_HASH")
    env.pop("BOOTSTRAP_ADMIN_EMAIL", None)
children = []


def stop(*args):
    raise SystemExit(0)


signal.signal(signal.SIGTERM, stop)
try:
    for cmd in [
        "python -m app.jobs",
        "celery -A app.jobs:queue beat -s /tmp/tomato-beat",
        "celery -A app.jobs:queue worker --pool=threads --concurrency=4 --without-gossip --without-mingle",
        "uvicorn app.render_demo:app --host 0.0.0.0 --port " + env.get("PORT", "10000"),
    ]:
        children.append(subprocess.Popen(cmd.split()))
    while all(child.poll() is None for child in children):
        time.sleep(1)
    raise SystemExit("A required process stopped")
finally:
    for child in children:
        child.terminate()
    for child in children:
        try:
            child.wait(timeout=4)
        except subprocess.TimeoutExpired:
            child.kill()
