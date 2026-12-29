"""Start a flow run: on a Celery worker, or in this process if Redis is down.

Every trigger (UI run, replay, webhook, schedule) goes through dispatch_graph()
so they all behave the same during an outage.

Inline runs execute the same Celery task locally, so status updates, traces and
alerts match a worker run.  Their task_id starts with "inline-", because Celery
knows nothing about them: they cannot be looked up, re-queued or revoked.
"""
import json
import logging
import os
import uuid
from concurrent.futures import ThreadPoolExecutor

import kombu.exceptions
import redis

log = logging.getLogger(__name__)

INLINE_PREFIX = "inline-"
INLINE_API = INLINE_PREFIX + "api-"
INLINE_SCHEDULER = INLINE_PREFIX + "scheduler-"

# kombu and redis-py errors do not inherit from OSError or RuntimeError.
BROKER_ERRORS = (kombu.exceptions.KombuError, redis.exceptions.RedisError, OSError, RuntimeError)

# Bounded, so a burst of runs during an outage cannot exhaust the API process.
_inline_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="inline-run")


def is_inline(task_id: str | None) -> bool:
    return bool(task_id) and task_id.startswith(INLINE_PREFIX)


def broker_available() -> bool:
    """Quick check that the broker answers.

    Without it, Celery spends about 20 s retrying before it reports an outage.
    Brokers other than Redis are assumed up; publishing reports their errors.
    """
    url = os.environ.get("CELERY_BROKER_URL") or os.environ.get("REDIS_URL", "redis://redis:6379/0")
    if not url.startswith(("redis://", "rediss://", "unix://")):
        return True
    try:
        client = redis.from_url(url, socket_connect_timeout=1, socket_timeout=1)
        try:
            client.ping()
        finally:
            client.close()
        return True
    except (redis.exceptions.RedisError, OSError, ValueError) as exc:
        log.warning("Broker unavailable: %s", exc)
        return False


def dispatch_graph(graph_id: int, payload: dict, *, workspace_id: int | None = None,
                   priority: int = 5, start_node_id: str | None = None,
                   prior_context: dict | None = None, background: bool = True) -> str:
    """Record a run, start it and return its task_id.

    background=False makes an inline run block until it finishes.  The scheduler
    uses that because its jobs already have their own threads.
    """
    from app.core.db import get_conn
    from app.worker import enqueue_graph

    args = [graph_id, payload]
    kwargs = {}
    if start_node_id:
        kwargs = {"start_node_id": start_node_id, "prior_context": prior_context or {}}

    queue = broker_available()
    run_uuid = str(uuid.uuid4())
    inline_id = (INLINE_API if background else INLINE_SCHEDULER) + run_uuid
    task_id = run_uuid if queue else inline_id

    # Record the run before starting it: a fast run could otherwise finish first
    # and its final status would be lost.
    with get_conn() as conn:
        conn.cursor().execute(
            "INSERT INTO runs(task_id, graph_id, status, initial_payload, workspace_id) "
            "VALUES(%s,%s,'queued',%s,%s)",
            (task_id, graph_id, json.dumps(payload), workspace_id),
        )

    if queue:
        try:
            enqueue_graph.apply_async(args=args, kwargs=kwargs, task_id=task_id, priority=priority)
            return task_id
        except BROKER_ERRORS as exc:
            log.warning("Could not queue run %s: %s", task_id, exc)
            with get_conn() as conn:
                conn.cursor().execute("UPDATE runs SET task_id=%s WHERE task_id=%s", (inline_id, task_id))
            task_id = inline_id

    log.warning("Running graph %s inline as %s", graph_id, task_id)
    if background:
        _inline_pool.submit(_run_inline, task_id, args, kwargs)
    else:
        _run_inline(task_id, args, kwargs)
    return task_id


def _run_inline(task_id: str, args: list, kwargs: dict) -> None:
    from app.core.db import update_run
    from app.worker import enqueue_graph
    try:
        outcome = enqueue_graph.apply(args=args, kwargs=kwargs, task_id=task_id)
        # The task records flow errors itself; this is for errors outside that.
        error = outcome.result if outcome.failed() else None
    except Exception as exc:
        error = exc
    if error is not None:
        log.error("Inline run %s crashed: %s", task_id, error)
        try:
            update_run(task_id, "failed", result={"error": str(error)})
        except Exception:
            log.exception("Could not record the failure of inline run %s", task_id)


def fail_interrupted_inline_runs(prefix: str) -> None:
    """At startup, close inline runs that ended when the process last stopped."""
    from app.core.db import get_conn
    with get_conn() as conn:
        conn.cursor().execute(
            "UPDATE runs SET status='failed', result=%s, updated_at=NOW() "
            "WHERE task_id LIKE %s AND status IN ('queued','running')",
            (json.dumps({"error": "Interrupted by a restart. Please re-run."}), prefix + "%"),
        )
