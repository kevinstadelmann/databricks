"""Data access: system-table queries (as the viewer) and run error messages (as the app).

Identity model, same as the AppKit version of this app:
- SQL queries run with the *viewer's* token (``x-forwarded-access-token``, needs the ``sql``
  user API scope), so everyone sees exactly what their own system-table grants allow.
  Deployed, a request without that token is refused: it never falls back to the app's
  service principal. Only local development (``LOCAL_DEV=1``) uses your CLI profile.
- Run error messages come from the Jobs API, which apps cannot call as the viewer. The app's
  service principal reads them (needs CAN_VIEW on the jobs), but only for runs that the
  viewer's own ``recent_failures`` query returned.
"""

from __future__ import annotations

import atexit
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from functools import cache, lru_cache
from pathlib import Path
from typing import Any

from cachetools import TTLCache
from databricks import sql
from databricks.sdk import WorkspaceClient
from databricks.sdk.core import Config
from flask import has_request_context, request

from run_errors import TaskError, summarize_task_error

log = logging.getLogger(__name__)
QUERY_DIR = Path(__file__).parent / "queries"
LOCAL_DEV = os.environ.get("LOCAL_DEV") == "1"

# Query results are cached per viewer for a few minutes: system tables only refresh every
# few minutes anyway, and each query costs several seconds on a small warehouse.
_results: TTLCache = TTLCache(maxsize=2000, ttl=300)
_errors: TTLCache = TTLCache(maxsize=1000, ttl=24 * 3600)  # finished runs never change
_lock = threading.Lock()
_pool = ThreadPoolExecutor(max_workers=4)

# Jobs API result states that mean the task itself failed (UPSTREAM_FAILED is a consequence).
FAILED_TASK_STATES = {"FAILED", "TIMEDOUT"}


class NotAuthenticated(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _config() -> Config:
    return Config()  # app service principal when deployed, CLI profile locally


@lru_cache(maxsize=1)
def _app_client() -> WorkspaceClient:
    return WorkspaceClient(config=_config())


@lru_cache(maxsize=1)
def workspace_id() -> str:
    return str(_app_client().get_workspace_id())


def workspace_url() -> str:
    host = _config().host or ""
    return (host if host.startswith("http") else f"https://{host}").rstrip("/")


@cache
def _load_sql(name: str) -> str:
    if not name.replace("_", "").isalnum():
        raise ValueError(f"invalid query name {name!r}")
    return (QUERY_DIR / f"{name}.sql").read_text()


def _viewer() -> tuple[str, str | None]:
    """(cache key, token) for the current request's viewer."""
    if has_request_context():
        token = request.headers.get("x-forwarded-access-token")
        user = request.headers.get("x-forwarded-user") or request.headers.get("x-forwarded-email")
        if token and user:
            return f"user:{user}", token
    if LOCAL_DEV:
        return "local", None
    raise NotAuthenticated("No user token: open the app through Databricks (user authorization).")


def _connect(token: str | None):
    cfg = _config()
    host = (cfg.host or "").removeprefix("https://").rstrip("/")
    http_path = f"/sql/1.0/warehouses/{os.environ['DATABRICKS_WAREHOUSE_ID']}"
    if token:
        return sql.connect(server_hostname=host, http_path=http_path, access_token=token)
    return sql.connect(server_hostname=host, http_path=http_path, credentials_provider=lambda: cfg.authenticate)


# Opening a warehouse session costs ~5 s and closing ~3 s, more than most queries take. Keep
# idle connections per viewer (keyed by viewer + token, so a refreshed token gets a new one)
# and reuse them; drop them after a while.
_IDLE_SECONDS = 15 * 60
_idle: dict[tuple[str, str | None], list[tuple[float, Any]]] = {}


def _close_quietly(conn: Any) -> None:
    try:
        conn.close()
    except Exception:
        log.debug("closing a warehouse connection failed", exc_info=True)


@contextmanager
def _connection(viewer: str, token: str | None):
    key = (viewer, token)
    conn = None
    now = time.monotonic()
    with _lock:
        pool = _idle.get(key, [])
        while pool and conn is None:
            since, candidate = pool.pop()
            if now - since < _IDLE_SECONDS:
                conn = candidate
            else:
                _pool.submit(_close_quietly, candidate)
        # sweep pools of other viewers whose tokens have gone stale
        for other in [k for k, v in _idle.items() if k != key and all(now - t >= _IDLE_SECONDS for t, _ in v)]:
            for _, stale in _idle.pop(other):
                _pool.submit(_close_quietly, stale)
    if conn is None:
        conn = _connect(token)
    try:
        yield conn
    except Exception:
        _pool.submit(_close_quietly, conn)  # don't reuse a connection in an unknown state
        raise
    with _lock:
        _idle.setdefault(key, []).append((time.monotonic(), conn))


@atexit.register
def _close_all() -> None:
    with _lock:
        conns = [c for pool in _idle.values() for _, c in pool]
        _idle.clear()
    for conn in conns:
        _close_quietly(conn)


def run_query(name: str, **params: Any) -> list[dict[str, Any]]:
    """Run config query `name` as the viewer, scoped to this workspace. Rows as dicts."""
    viewer, token = _viewer()
    key = (viewer, name, tuple(sorted(params.items())))
    with _lock:
        if key in _results:
            return _results[key]

    bound = {"workspaceId": workspace_id(), **params}
    with _connection(viewer, token) as conn, conn.cursor() as cur:
        cur.execute(_load_sql(name), bound)
        columns = [c[0] for c in cur.description]
        rows = [dict(zip(columns, row)) for row in cur.fetchall()]

    with _lock:
        _results[key] = rows
    return rows


def _load_run_errors(run_id: int) -> list[TaskError]:
    """As the app's service principal: error messages of the failed tasks of one run."""
    w = _app_client()
    run = w.jobs.get_run(run_id)

    # Retried tasks appear once per attempt; only the latest attempt counts.
    latest: dict[str, Any] = {}
    for task in run.tasks or []:
        prev = latest.get(task.task_key)
        if prev is None or (task.attempt_number or 0) >= (prev.attempt_number or 0):
            latest[task.task_key] = task
    failed = [t for t in latest.values() if t.state and t.state.result_state and t.state.result_state.value in FAILED_TASK_STATES][:5]

    if not failed:
        message = (run.state.state_message if run.state else None) or (
            run.status.termination_details.message if run.status and run.status.termination_details else None
        )
        return [summarize_task_error("run", state_message=message)] if message else []

    errors = []
    for task in failed:
        try:
            out = w.jobs.get_run_output(task.run_id)
        except Exception:  # noqa: BLE001 - one task's output failing shouldn't hide the others
            out = None
        errors.append(
            summarize_task_error(
                task.task_key,
                error=getattr(out, "error", None),
                error_trace=getattr(out, "error_trace", None),
                logs=getattr(out, "logs", None),
                state_message=task.state.state_message if task.state else None,
            )
        )
    return errors


def run_errors(run_ids: list[str]) -> dict[str, list[TaskError] | str]:
    """Errors per run id (list of TaskError, or a short reason string if unavailable).

    Callers must only pass run ids that came from the viewer's own query results.
    """

    def one(run_id: str) -> list[TaskError] | str:
        with _lock:
            if run_id in _errors:
                return _errors[run_id]
        try:
            value: list[TaskError] | str = _load_run_errors(int(run_id))
        except Exception as e:  # noqa: BLE001
            text = str(e)
            if any(w in text.lower() for w in ("permission", "not authorized", "forbidden", "does not have")):
                return "Error message not available: the app's service principal needs CAN_VIEW on this job."
            return "Error message could not be loaded."
        with _lock:
            _errors[run_id] = value
        return value

    return dict(zip(run_ids, _pool.map(one, run_ids)))
