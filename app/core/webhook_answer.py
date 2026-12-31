"""Wait for the Answer Webhook step of a run, so its answer can go back to the caller.

The worker reports every step in the run's Redis stream (see _make_run_publisher
in app/worker.py), which this reads.
"""
import asyncio
import json
import logging
import os

import redis.asyncio
from redis.exceptions import RedisError

log = logging.getLogger(__name__)

STEP = "action.webhook_response"
LONGEST_WAIT = 30   # seconds; many services give up around then


def has_answer_step(nodes: list[dict]) -> bool:
    return any(STEP in (n.get("type"), (n.get("data") or {}).get("type"))
               and not (n.get("data") or {}).get("disabled") for n in nodes)


async def wait_for_answer(task_id: str, longest: float = LONGEST_WAIT) -> dict | None:
    """The output of the step, {"failed": True} when the run failed before it, or None when there is no answer."""
    client = redis.asyncio.from_url(os.environ.get("REDIS_URL", "redis://redis:6379/0"), socket_connect_timeout=2)
    try:
        async with asyncio.timeout(longest):
            last = "0"
            while True:
                for _, events in await client.xread({f"run:{task_id}:stream": last}, block=1000):
                    for last, fields in events:
                        event = json.loads(fields[b"event"])
                        if event.get("type") == "node_done" and event.get("node_type") == STEP and event.get("status") == "ok":
                            return event["output"]
                        if event.get("type") == "run_done":
                            return {"failed": True} if event.get("status") in ("failed", "dead") else None
    except TimeoutError:
        return None
    except (RedisError, OSError) as exc:
        log.warning("Could not wait for the answer of run %s: %s", task_id, exc)
        return None
    finally:
        await client.aclose()
