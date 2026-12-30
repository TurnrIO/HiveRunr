"""Schedules router."""
from json import JSONDecodeError
import json as _json
import logging
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel
from typing import Optional

from app.deps import _check_admin, _require_writer, _resolve_workspace, _visible_graph_ids, _is_default_workspace
from app.core.db import list_schedules, create_schedule, update_schedule, toggle_schedule, delete_schedule, get_schedule, get_graph
from app.core.cron import cron_trigger

log = logging.getLogger(__name__)
router = APIRouter()


@router.get("/api/schedules")
def api_schedules(request: Request):
    user = _check_admin(request)
    workspace_id = _resolve_workspace(request, user)
    return list_schedules(workspace_id=workspace_id, graph_ids=_visible_graph_ids(user))


class ScheduleCreate(BaseModel):
    name: str
    graph_id: Optional[int] = None
    workflow: Optional[str] = None
    cron: Optional[str] = None
    payload: dict = {}
    timezone: str = "UTC"
    run_at: Optional[str] = None   # ISO datetime string for one-shot schedules


class ScheduleUpdate(BaseModel):
    name: str
    graph_id: Optional[int] = None
    workflow: Optional[str] = None
    cron: Optional[str] = None
    payload: dict = {}
    timezone: str = "UTC"
    run_at: Optional[str] = None


def _get_own_schedule(sid: int, request: Request, min_scope: str = "manage") -> dict:
    """The schedule, if it exists and belongs to the caller's workspace."""
    user = _require_writer(request, min_scope)
    workspace_id = _resolve_workspace(request, user)
    s = get_schedule(sid)
    if not s:
        raise HTTPException(status_code=404, detail="Schedule not found")
    if workspace_id is not None and s.get("workspace_id") != workspace_id:
        raise HTTPException(status_code=403, detail="Forbidden")
    return s


def _check_flow(graph_id: int | None, workspace_id: int | None) -> dict | None:
    """The flow a schedule starts. It must belong to the schedule's workspace."""
    if graph_id is None:
        return None
    g = get_graph(graph_id)
    if not g or (workspace_id is not None and g.get("workspace_id") != workspace_id):
        raise HTTPException(404, "Flow not found in this workspace")
    return g


def _check_script(body, user: dict):
    """Scripts are not part of a workspace, so only a token of the default one may schedule them."""
    if body.graph_id is None and "token_scope" in user and not _is_default_workspace(user["token_workspace_id"]):
        raise HTTPException(403, "This needs an API token of the default workspace")


def _reject_canvas_schedule(s: dict):
    if s.get("node_id"):
        raise HTTPException(409, "This schedule comes from a Cron Schedule step. Change it in the flow's canvas.")


def _check_cron(body):
    if body.run_at:
        return
    try:
        cron_trigger(body.cron, body.timezone)
    except (ValueError, KeyError) as exc:
        raise HTTPException(422, f"Invalid schedule: {exc}")


@router.post("/api/schedules")
def api_create_schedule(body: ScheduleCreate, request: Request):
    user = _require_writer(request)
    workspace_id = _resolve_workspace(request, user)
    _check_cron(body)
    _check_script(body, user)
    _check_flow(body.graph_id, workspace_id)
    return create_schedule(
        body.name, body.workflow, body.graph_id,
        body.cron, body.payload, body.timezone, body.run_at,
        workspace_id=workspace_id,
    )


@router.put("/api/schedules/{sid}")
def api_update_schedule(sid: int, body: ScheduleUpdate, request: Request):
    s = _get_own_schedule(sid, request)
    _reject_canvas_schedule(s)
    _check_cron(body)
    _check_script(body, _require_writer(request))
    _check_flow(body.graph_id, s.get("workspace_id"))
    return update_schedule(
        sid, body.name, body.workflow, body.graph_id,
        body.cron, body.payload, body.timezone, body.run_at,
    )


@router.post("/api/schedules/{sid}/toggle")
def api_toggle_schedule(sid: int, request: Request):
    _get_own_schedule(sid, request)
    toggle_schedule(sid)
    return {"id": sid}


@router.delete("/api/schedules/{sid}")
def api_delete_schedule(sid: int, request: Request):
    _reject_canvas_schedule(_get_own_schedule(sid, request))
    delete_schedule(sid)
    return {"deleted": True}


@router.post("/api/schedules/{sid}/run-now")
def api_run_schedule_now(sid: int, request: Request):
    """"Manually trigger a schedule immediately, using its stored payload."""
    s = _get_own_schedule(sid, request, "run")
    if not s.get("graph_id"):
        raise HTTPException(status_code=400, detail="Schedule has no graph_id — cannot trigger manually")

    from app.core.dispatch import dispatch_graph
    payload = s.get("payload") or {}
    if isinstance(payload, str):
        try:
            payload = _json.loads(payload)
        except JSONDecodeError:
            payload = {}

    graph_id = s["graph_id"]
    g = _check_flow(graph_id, s.get("workspace_id"))
    task_id = dispatch_graph(
        graph_id,
        payload,
        workspace_id=s.get("workspace_id"),
        priority=g.get("priority", 5),
    )

    log.info("Manual trigger: schedule %s → graph %s (task %s)", sid, graph_id, task_id)
    return {"queued": True, "task_id": task_id, "graph_id": graph_id}


@router.get("/api/schedules/next-run")
def api_cron_next_run(
    cron:     str = Query(..., description="5-part cron expression"),
    timezone: str = Query("UTC", description="IANA timezone name"),
    count:    int = Query(5, ge=1, le=20, description="How many future dates to return"),
):
    """Validate a cron expression and return the next N fire times."""
    try:
        import datetime as _dt
        import pytz

        try:
            tz = pytz.timezone(timezone)
        except pytz.UnknownTimeZoneError:
            return {"valid": False, "error": f"Unknown timezone: {timezone}"}

        trigger = cron_trigger(cron, tz)
        now = _dt.datetime.now(_dt.timezone.utc)
        next_times = []
        t = now
        for _ in range(count):
            t = trigger.get_next_fire_time(None, t)
            if t is None:
                break
            next_times.append(t.isoformat())
            t = t + _dt.timedelta(seconds=1)

        return {"valid": True, "next": next_times}

    except (ValueError, TypeError) as exc:
        return {"valid": False, "error": str(exc)}
