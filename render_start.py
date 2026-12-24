"""Single-instance Render evaluation stack. Stop the instance if any child exits."""
import os
import signal
import subprocess
import time

env = os.environ
if ".pooler.supabase.com:" in env["DATABASE_URL"]:
    env["DB_POOL_SIZE"] = "3"
    env["DB_OVERFLOW"] = "0"
env["RENDER_OUTBOX_WORKER"] = "true"
env["DATABASE_URL"] = env["DATABASE_URL"].replace("postgresql://", "postgresql+psycopg://", 1)
env["CELERY_BROKER_URL"] = env["REDIS_URL"]
subprocess.run(["alembic", "upgrade", "head"], check=True)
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
        "python -m app.outbox_worker",
        "uvicorn app.render_demo:app --no-access-log --host 0.0.0.0 --port " + env.get("PORT", "10000"),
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
