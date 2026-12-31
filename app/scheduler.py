"""HiveRunr scheduler — cron-driven workflow dispatcher.

HA / leader-election design
───────────────────────────
Multiple scheduler replicas can run simultaneously; only the one that
holds the Redis leader lock will actually fire jobs.  The others sit in
standby and take over within one lock TTL if the leader crashes or is
restarted.

Lock mechanics (Redis SET NX PX):
  • Lock key:      hiverunr:scheduler:leader
  • TTL:           SCHEDULER_LOCK_TTL_MS  (default 45 000 ms = 45 s)
  • Refresh every: SCHEDULER_LOCK_REFRESH_S (default 15 s)
  • Standby poll:  SCHEDULER_STANDBY_POLL_S (default 10 s)

Each replica generates a unique token on startup and uses that token as
the lock value.  Only the process whose token matches the stored value is
allowed to refresh or release the lock — preventing a slow process from
accidentally releasing a lock already taken over by a new leader.

Failover latency ≤ lock TTL (45 s by default).  For tighter failover,
lower SCHEDULER_LOCK_TTL_MS but keep refresh_period < TTL/2 to avoid
accidental expiry under normal load.

Graceful fallback: if Redis is unreachable at startup the scheduler runs
in single-instance mode (no HA, same behaviour as before this change).
"""
import os
import time
import uuid
import logging
import psycopg2
import secrets as _secrets

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger

# Load secrets before DB connection (DATABASE_URL may come from provider)
from app.core.secrets import load_secrets
load_secrets()
from app.telemetry import setup_tracing
setup_tracing()

from app.core.db import (
    PlanLimitReached, init_db, list_schedules, delete_schedule, purge_expired_sessions, update_run,
    record_run, record_refused_run, forget_old_run_counts,
)
from app.core.cron import cron_trigger
from app.core.settings import env_int, exit_on_errors, log_warnings
from app.core.dispatch import INLINE_SCHEDULER, fail_interrupted_inline_runs

log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

# ── tuning knobs ──────────────────────────────────────────────────────────────
_LOCK_KEY       = "hiverunr:scheduler:leader"
_LOCK_TTL_MS    = env_int("SCHEDULER_LOCK_TTL_MS")  # 45 s
_REFRESH_S      = env_int("SCHEDULER_LOCK_REFRESH_S")     # refresh every 15 s
_STANDBY_POLL_S = env_int("SCHEDULER_STANDBY_POLL_S")     # standby check every 10 s
_INSTANCE_ID    = _secrets.token_hex(8)   # unique identity for this process


def _redis_client():
    """Return a Redis client using REDIS_URL (same broker URL as Celery)."""
    import redis as _redis
    url = os.environ.get("REDIS_URL", "redis://redis:6379/0")
    return _redis.from_url(url, socket_connect_timeout=5, socket_timeout=5)


def _try_acquire(r) -> bool:
    """Attempt to acquire the leader lock. Returns True if this instance won."""
    result = r.set(_LOCK_KEY, _INSTANCE_ID, px=_LOCK_TTL_MS, nx=True)
    return result is True


# Lua script: extend TTL only if this instance still owns the lock.
_REFRESH_SCRIPT = """
if redis.call("GET", KEYS[1]) == ARGV[1] then
    return redis.call("PEXPIRE", KEYS[1], ARGV[2])
else
    return 0
end
"""

# Lua script: delete the key only if this instance still owns it.
_RELEASE_SCRIPT = """
if redis.call("GET", KEYS[1]) == ARGV[1] then
    return redis.call("DEL", KEYS[1])
else
    return 0
end
"""


def _try_refresh(r) -> bool:
    """Extend the lock TTL atomically. Returns False if lock was lost."""
    result = r.eval(_REFRESH_SCRIPT, 1, _LOCK_KEY, _INSTANCE_ID, _LOCK_TTL_MS)
    return bool(result)


def _release(r):
    """Release the lock atomically (no-op if we no longer own it)."""
    r.eval(_RELEASE_SCRIPT, 1, _LOCK_KEY, _INSTANCE_ID)


# ── job factory ───────────────────────────────────────────────────────────────
def _make_job(sched, scheduler_ref=None):
    sid = sched["id"]
    is_one_shot = bool(sched.get("run_at"))

    def job():
        try:
            start()
        except PlanLimitReached as exc:
            log.warning("Schedule %s skipped: %s", sid, exc)
            script = (sched.get("workflow") or "").removeprefix("script:") or None
            record_refused_run(sched["workspace_id"], f"Not started by its schedule. {exc}",
                               graph_id=sched.get("graph_id"), workflow=None if sched.get("graph_id") else script)
        # Auto-delete one-shot schedules after they fire
        if is_one_shot:
            try:
                delete_schedule(sid)
                log.info("One-shot schedule %s fired and removed", sid)
            except (AttributeError, KeyError, RuntimeError) as exc:
                log.warning("Could not auto-delete one-shot schedule %s: %s", sid, exc)

    def start():
        from app.worker import enqueue_workflow, enqueue_script
        import json as _json
        payload = (
            _json.loads(sched["payload"])
            if isinstance(sched["payload"], str)
            else (sched["payload"] or {})
        )
        if sched.get("graph_id"):
            from app.core.db import get_graph
            from app.core.dispatch import dispatch_graph
            graph = get_graph(sched["graph_id"])
            if graph and None not in (graph.get("workspace_id"), sched.get("workspace_id")) \
                    and graph["workspace_id"] != sched["workspace_id"]:
                log.warning("Schedule %s skipped: its flow belongs to another workspace", sid)
            elif graph and graph["enabled"]:
                dispatch_graph(
                    sched["graph_id"],
                    payload,
                    workspace_id=sched.get("workspace_id"),
                    priority=graph["priority"],
                    background=False,
                )
            else:
                log.info("Schedule %s skipped: its flow is switched off", sid)
        elif sched.get("workflow", "").startswith("script:"):
            script_name = sched["workflow"][len("script:"):]
            task_id = str(uuid.uuid4())
            record_run(task_id, sched.get("workspace_id"), workflow=script_name)
            enqueue_script.apply_async(args=[script_name, payload], task_id=task_id)
        elif sched.get("workflow"):
            enqueue_workflow.delay(sched["workflow"], payload)
    return job


# ── schedule sync ─────────────────────────────────────────────────────────────
def _sync_schedules(scheduler, known: dict):
    """Add/remove APScheduler jobs to match the enabled rows in the DB."""
    schedules = list_schedules()
    current_ids = {s["id"] for s in schedules if s["enabled"]}

    # Remove stale jobs
    for sid in list(known):
        if sid not in current_ids:
            try:
                scheduler.remove_job(str(sid))
            except (AttributeError, KeyError, RuntimeError):
                pass
            del known[sid]

    # Add new jobs, and replace those whose schedule was edited
    for s in schedules:
        if not s["enabled"]:
            continue
        sid = s["id"]
        version = [str(s.get(k)) for k in ("cron", "timezone", "run_at", "graph_id", "workflow", "payload", "workspace_id")]
        if known.get(sid) != version:
            known[sid] = version   # also when it fails: report an invalid schedule once, not on every tick
            try:
                run_at = s.get("run_at")
                if run_at:
                    # One-shot: fire at the specified datetime then auto-delete
                    import datetime as _dt
                    if isinstance(run_at, str):
                        run_at_dt = _dt.datetime.fromisoformat(run_at.replace("Z", "+00:00"))
                    else:
                        run_at_dt = run_at
                    trigger = DateTrigger(run_date=run_at_dt)
                    log.info("Scheduled (once): %s at %s", s["name"], run_at)
                else:
                    trigger = cron_trigger(s["cron"], s.get("timezone") or "UTC")
                    log.info("Scheduled: %s (%s)", s["name"], s["cron"])
                scheduler.add_job(
                    _make_job(s),
                    trigger,
                    id=str(sid),
                    replace_existing=True,
                )
            except (RuntimeError, OSError, ValueError, KeyError) as e:
                log.error("Failed to schedule %s: %s", s["name"], e)
                if scheduler.get_job(str(sid)):
                    scheduler.remove_job(str(sid))


# ── leader execution ──────────────────────────────────────────────────────────
def _purge_sessions():
    """Nightly maintenance job — remove sessions past their expires_at."""
    try:
        purge_expired_sessions()
        log.info("Session purge complete")
    except (AttributeError, OSError) as exc:
        log.warning("Session purge failed: %s", exc)


def _auto_trim_runs():
    """Nightly job — apply the configured run retention policy."""
    try:
        forget_old_run_counts()
        from app.core.db import get_retention_policy, trim_runs_by_count, trim_runs_by_age
        policy = get_retention_policy()
        if not policy["enabled"]:
            log.info("Auto-trim: retention policy disabled — skipping")
            return
        if policy["mode"] == "age":
            deleted = trim_runs_by_age(policy["days"])
            log.info("Auto-trim: deleted %d runs older than %d days", deleted, policy["days"])
        else:
            deleted = trim_runs_by_count(policy["count"])
            log.info("Auto-trim: deleted %d runs, kept %d most recent", deleted, policy["count"])
    except (AttributeError, OSError) as exc:
        log.warning("Auto-trim failed: %s", exc)


def _run_as_leader(r):
    """Run APScheduler for as long as we hold the lock.

    On each refresh tick we both extend the lock TTL and re-sync the
    schedule table, so changes made in the UI take effect within
    SCHEDULER_LOCK_REFRESH_S seconds.
    """
    log.info("Scheduler [%s] became LEADER — starting job execution", _INSTANCE_ID)
    scheduler = BlockingScheduler()
    known: dict = {}

    def refresh_and_sync():
        if not _try_refresh(r):
            log.warning(
                "Scheduler [%s] lost the leader lock — yielding to new leader",
                _INSTANCE_ID,
            )
            scheduler.shutdown(wait=False)
            return
        _sync_schedules(scheduler, known)

    _sync_schedules(scheduler, known)
    scheduler.add_job(
        refresh_and_sync, "interval", seconds=_REFRESH_S, id="__leader_refresh__"
    )
    # Nightly maintenance: purge sessions that have passed their expires_at
    scheduler.add_job(
        _purge_sessions, CronTrigger(hour=2, minute=0), id="__session_purge__"
    )
    # Nightly maintenance: auto-trim run history per retention policy
    scheduler.add_job(
        _auto_trim_runs, CronTrigger(hour=3, minute=0), id="__auto_trim__"
    )

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        _release(r)
        log.info("Scheduler [%s] released leader lock", _INSTANCE_ID)


# ── fallback: no Redis ─────────────────────────────────────────────────────────
def _run_standalone():
    """Single-instance fallback when Redis is unavailable."""
    log.info("Scheduler [%s] running in standalone mode (no HA)", _INSTANCE_ID)
    scheduler = BlockingScheduler()
    known: dict = {}

    def refresh():
        _sync_schedules(scheduler, known)

    _sync_schedules(scheduler, known)
    scheduler.add_job(refresh, "interval", seconds=30, id="__refresh__")
    scheduler.add_job(
        _purge_sessions, CronTrigger(hour=2, minute=0), id="__session_purge__"
    )
    scheduler.add_job(
        _auto_trim_runs, CronTrigger(hour=3, minute=0), id="__auto_trim__"
    )
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        pass


# ── entry point ───────────────────────────────────────────────────────────────
def main():
    exit_on_errors()
    log_warnings()
    init_db()
    fail_interrupted_inline_runs(INLINE_SCHEDULER)
    log.info(
        "Scheduler [%s] starting (lock_ttl=%dms refresh=%ds standby_poll=%ds)",
        _INSTANCE_ID, _LOCK_TTL_MS, _REFRESH_S, _STANDBY_POLL_S,
    )

    try:
        r = _redis_client()
        r.ping()
    except (OSError, RuntimeError) as exc:
        log.warning(
            "Redis unavailable (%s) — running in standalone mode (no HA)", exc
        )
        _run_standalone()
        return

    while True:
        if _try_acquire(r):
            _run_as_leader(r)
            # Lost the lock or was shut down — wait before trying again
            time.sleep(_STANDBY_POLL_S)
        else:
            owner = r.get(_LOCK_KEY)
            owner_str = owner.decode() if owner else "unknown"
            log.debug(
                "Scheduler [%s] standby — current leader: %s", _INSTANCE_ID, owner_str
            )
            time.sleep(_STANDBY_POLL_S)


if __name__ == "__main__":
    main()
