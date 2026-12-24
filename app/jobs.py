import logging
import time
from celery import Celery
from .core import transaction, env, cache
from .dispatch import dispatch, expire

queue = Celery("tomato", broker=env("CELERY_BROKER_URL"))
queue.conf.update(
    worker_enable_remote_control=False,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_ignore_result=True,
    broker_transport_options={"confirm_publish": True},
    beat_schedule={"expiry": dict(task="expire", schedule=1.0)},
)


@queue.task(name="expire")
def sweep():
    with transaction() as db:
        expire(db)


@queue.task(name="consume", bind=True, max_retries=5)
def consume(self, eid):
    try:
        with transaction() as db:
            event = db.one(
                "select * from outbox where id=%s and done is null and not dead for update",
                eid,
            )
            if not event:
                return
            if event.event in ("order.ready", "dispatch.retry", "offer.expired"):
                dispatch(db, event)
            db.run("update outbox set done=clock_timestamp() where id=%s", eid)
        cache.publish("order:" + event.order_id, event.event)
    except Exception as exc:
        if self.request.retries < 5:
            raise self.retry(exc=exc, countdown=2**self.request.retries)
        with transaction() as db:
            db.run("update outbox set dead=true where id=%s and done is null", eid)
        raise


def publish():
    with transaction() as db:
        batch = db.all(
            """select id from outbox where done is null and not dead and due<=now() and (sent is null or sent<now()-interval '90 seconds') order by due limit 50 for update skip locked"""
        )
        for row in batch:
            consume.apply_async(args=[row.id], retry=False)
        if batch:
            db.run(
                "update outbox set sent=clock_timestamp() where id=any(%s)",
                [r.id for r in batch],
            )
        return len(batch)


if __name__ == "__main__":
    while True:
        try:
            if not publish():
                time.sleep(float(env("DB_POLL_SECONDS", "0.15")))
        except Exception:
            logging.exception("publish failed")
            time.sleep(2)
