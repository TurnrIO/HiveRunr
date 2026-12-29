"""Close runs whose final status never reached the database.

Celery reports PENDING for every task it has no result for, which includes tasks
that are waiting or still running.  PENDING therefore never means "lost" here.
A run is lost only if no worker knows about it on two checks in a row and, for a
run that has not started, the broker holds no undelivered tasks.

Runs are never re-queued automatically: a second execution could repeat side
effects such as sent messages.
"""
import logging
import threading
import time

import psycopg2.extras
from kombu.exceptions import ChannelError

from app.core.dispatch import INLINE_PREFIX, broker_available

log = logging.getLogger(__name__)

LOST_AFTER_S = 120      # do not question younger runs
CHECK_INTERVAL_S = 30   # asking the workers takes a second or two
LOST_ERROR = "The worker stopped before this run finished. Please re-run."

_check_lock = threading.Lock()
_last_check = 0.0
_missing: set[str] = set()   # runs no worker knew about on the previous check


def reconcile_runs() -> None:
    """Sync open runs with Celery. Cheap enough to call on every Runs page load."""
    global _last_check
    try:
        rows = _open_runs()
        if not rows or not broker_available():
            return
        unknown = [r for r in rows if not _apply_celery_result(r["task_id"])]
        old = {r["task_id"]: r["status"] for r in unknown if r["age_seconds"] > LOST_AFTER_S}
        if old and time.monotonic() - _last_check >= CHECK_INTERVAL_S:
            _last_check = time.monotonic()
            threading.Thread(target=_check_lost, args=(old,), name="lost-run-check", daemon=True).start()
    except Exception:
        # Housekeeping must never break the page that triggered it.
        log.exception("Run reconciliation failed")


def _open_runs() -> list:
    from app.core.db import get_conn
    with get_conn() as conn:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        # Celery does not know inline runs and would report them lost.
        cur.execute(
            "SELECT task_id, status, EXTRACT(EPOCH FROM (NOW() - created_at)) AS age_seconds "
            "FROM runs WHERE status IN ('queued','running') "
            "AND created_at < NOW() - INTERVAL '5 seconds' AND task_id NOT LIKE %s",
            (INLINE_PREFIX + "%",),
        )
        return cur.fetchall()


def _apply_celery_result(task_id: str) -> bool:
    """Store the task's outcome if Celery has one. Returns False if it does not."""
    from celery.result import AsyncResult
    from app.core.db import close_open_run
    from app.worker import app as celery_app

    res = AsyncResult(task_id, app=celery_app)
    state = res.state
    if state == "SUCCESS":
        value = res.result
        close_open_run(task_id, "succeeded", value if isinstance(value, dict) else {"output": str(value)})
    elif state == "FAILURE":
        close_open_run(task_id, "failed", {"error": str(res.result) or "Task failed (check worker logs)"})
    elif state == "REVOKED":
        close_open_run(task_id, "cancelled", {"cancelled_by": "celery_revoke"})
    else:
        return False
    return True


def _check_lost(runs: dict[str, str]) -> None:
    """Fail the given runs ({task_id: status}) that no worker knows about."""
    global _missing
    if not _check_lock.acquire(blocking=False):
        return
    try:
        from app.core.db import close_open_run
        # Queue first, then workers: tasks only move in that direction, so one
        # that is picked up in between is still found.
        none_waiting = _tasks_waiting() == 0
        known = _tasks_known_to_workers(list(runs))
        if known is None:
            return  # no worker answered, so nothing can be concluded
        # A run that has not started may be any of the waiting tasks.
        missing = {t for t, status in runs.items()
                   if t not in known and (status == "running" or none_waiting)}
        # A second miss is required in case one of several workers answered late.
        for task_id in missing & _missing:
            if close_open_run(task_id, "failed", {"error": LOST_ERROR}):
                log.warning("Run %s was lost and is now marked failed", task_id)
        _missing = missing - _missing
    except Exception:
        log.exception("Lost-run check failed")
    finally:
        _check_lock.release()


def _tasks_waiting() -> int:
    """Count tasks the broker still holds and will deliver to a worker."""
    from app.worker import app as celery_app
    with celery_app.connection_for_read() as conn:
        channel = conn.default_channel
        try:
            waiting = channel.queue_declare(celery_app.conf.task_default_queue, passive=True).message_count
        except ChannelError:
            waiting = 0  # Redis has no key for an empty queue
        # Tasks a worker fetched but did not start. If that worker dies, Redis
        # hands them out again after the visibility timeout (one hour).
        unacked_key = getattr(channel, "unacked_key", None)
        if unacked_key:
            waiting += channel.client.hlen(unacked_key)
        return waiting


def _tasks_known_to_workers(task_ids: list[str]) -> set[str] | None:
    """Task IDs that a worker is running or holding, or None if none answered."""
    from app.worker import app as celery_app
    replies = celery_app.control.inspect(timeout=2).query_task(*task_ids)
    if not replies:
        return None
    return {task_id for tasks in replies.values() for task_id in tasks}
