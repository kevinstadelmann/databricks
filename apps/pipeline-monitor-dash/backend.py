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

import logging
import os
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import date, datetime
from functools import cache, lru_cache
from pathlib import Path
from typing import Any

import requests
from cachetools import TTLCache
from databricks.sdk import WorkspaceClient
from databricks.sdk.core import Config
from flask import has_request_context, request
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from run_errors import TaskError, summarize_task_error

log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
QUERY_DIR = Path(__file__).parent / "queries"
LOCAL_DEV = os.environ.get("LOCAL_DEV") == "1"

# Query results are cached per viewer. Each system-table query costs several seconds on a small
# warehouse (mostly planning), and the tables only refresh every few minutes anyway. Results
# younger than FRESH_S are served as they are; older ones (up to MAX_AGE_S) are served at once
# and refreshed in the background, so the next view is current without anyone waiting.
FRESH_S = 600
MAX_AGE_S = 3600
_results: TTLCache = TTLCache(maxsize=2000, ttl=MAX_AGE_S)  # key -> (fetched_at, rows)
_errors: TTLCache = TTLCache(maxsize=1000, ttl=24 * 3600)  # finished runs never change
_job_details: TTLCache = TTLCache(maxsize=1000, ttl=3600)
_lock = threading.Lock()
_pool = ThreadPoolExecutor(max_workers=8)

# Jobs API result states that mean the task itself failed (UPSTREAM_FAILED is a consequence).
FAILED_TASK_STATES = {"FAILED", "TIMEDOUT"}


class NotAuthenticated(RuntimeError):
    pass


_config_lock = threading.Lock()


@lru_cache(maxsize=1)
def _config() -> Config:
    # app service principal when deployed, CLI profile locally; built once even when the first
    # callbacks arrive in parallel (building it can take seconds)
    with _config_lock:
        return Config()


@lru_cache(maxsize=1)
def _app_client() -> WorkspaceClient:
    return WorkspaceClient(config=_config())


_workspace_id_lock = threading.Lock()


@lru_cache(maxsize=1)
def workspace_id() -> str:
    with _workspace_id_lock:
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


# --------------------------------------------------------------------------- SQL execution
#
# Queries go through the SQL Statement Execution API (REST), like AppKit does. The Python SQL
# connector opens a warehouse session per connection (~5 s, and ~3 s to close it), which made
# the first page load about three times slower.

_STATEMENTS = "/api/2.0/sql/statements"
_WAIT = "30s"  # the API holds the request up to this long, then we poll
_DEADLINE_S = 170  # below gunicorn's 180 s timeout

_http = requests.Session()
# Reset connections happen now and then; retrying a read-only SELECT is harmless.
_http.mount(
    "https://",
    HTTPAdapter(max_retries=Retry(total=4, connect=4, read=3, status=0, backoff_factor=0.3, allowed_methods=None)),
)


class QueryFailed(RuntimeError):
    pass


def _auth_headers(token: str | None) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"} if token else _config().authenticate()


def _param(name: str, value: Any) -> dict[str, Any]:
    if isinstance(value, bool) or not isinstance(value, int):
        return {"name": name, "value": None if value is None else str(value), "type": "STRING"}
    return {"name": name, "value": str(value), "type": "INT"}


def _convert(type_name: str, value: str | None) -> Any:
    """JSON_ARRAY results are strings; give them the Python types the UI expects."""
    if value is None:
        return None
    if type_name in ("INT", "LONG", "SHORT", "BYTE"):
        return int(value)
    if type_name in ("DOUBLE", "FLOAT", "DECIMAL"):
        return float(value)
    if type_name == "BOOLEAN":
        return value == "true"
    if type_name in ("TIMESTAMP", "TIMESTAMP_NTZ"):
        return datetime.fromisoformat(value)
    if type_name == "DATE":
        return date.fromisoformat(value)
    return value


def _call(method: str, path: str, token: str | None, **kwargs: Any) -> dict[str, Any]:
    r = _http.request(method, workspace_url() + path, headers=_auth_headers(token), timeout=60, **kwargs)
    if r.status_code >= 400:
        try:
            message = r.json().get("message") or r.text
        except ValueError:
            message = r.text
        raise QueryFailed(f"{r.status_code}: {message}"[:500])
    return r.json()


def _execute(token: str | None, statement: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    body = {
        "statement": statement,
        "warehouse_id": os.environ["DATABRICKS_WAREHOUSE_ID"],
        "parameters": [_param(k, v) for k, v in params.items()],
        "wait_timeout": _WAIT,
        "on_wait_timeout": "CONTINUE",
        "disposition": "INLINE",
        "format": "JSON_ARRAY",
    }
    deadline = time.monotonic() + _DEADLINE_S
    resp = _call("POST", _STATEMENTS, token, json=body)
    while resp["status"]["state"] in ("PENDING", "RUNNING"):
        if time.monotonic() > deadline:
            _call("POST", f"{_STATEMENTS}/{resp['statement_id']}/cancel", token)
            raise QueryFailed("The query took too long and was cancelled. Try a shorter window.")
        time.sleep(1)
        resp = _call("GET", f"{_STATEMENTS}/{resp['statement_id']}", token)
    if resp["status"]["state"] != "SUCCEEDED":
        raise QueryFailed(resp["status"].get("error", {}).get("message") or resp["status"]["state"])

    columns = [(c["name"], c["type_name"]) for c in resp["manifest"]["schema"]["columns"]]
    rows: list[dict[str, Any]] = []
    result = resp.get("result") or {}
    while True:
        rows += [{n: _convert(t, v) for (n, t), v in zip(columns, row)} for row in result.get("data_array") or []]
        link = result.get("next_chunk_internal_link")
        if not link:
            return rows
        result = _call("GET", link, token)


# Running queries per (viewer, query, params): a second caller waits for the first instead of
# running the same query again (e.g. a prefetch that is still running when the user clicks).
_inflight: dict[tuple, Future] = {}


def _cached_query(viewer: str, token: str | None, name: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    key = (viewer, name, tuple(sorted(params.items())))
    with _lock:
        hit = _results.get(key)
        future = _inflight.get(key)
    if hit is not None:
        fetched_at, rows = hit
        if time.monotonic() - fetched_at > FRESH_S and future is None:
            _pool.submit(_refresh, key, token, name, params)
        return rows
    if future is not None:
        return future.result()
    return _refresh(key, token, name, params)


def _refresh(key: tuple, token: str | None, name: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    """Run the query unless it is already running for this key; then wait for that run."""
    with _lock:
        future = _inflight.get(key)
        owner = future is None
        if owner:
            future = _inflight[key] = Future()
    if not owner:
        return future.result()

    started = time.monotonic()
    try:
        rows = _execute(token, _load_sql(name), {"workspaceId": workspace_id(), **params})
        log.info("query %s: %d rows in %.1f s", name, len(rows), time.monotonic() - started)
    except BaseException as e:
        with _lock:
            _inflight.pop(key, None)
        future.set_exception(e)
        log.info("query %s failed after %.1f s: %s", name, time.monotonic() - started, e)
        raise
    with _lock:
        _results[key] = (time.monotonic(), rows)
        _inflight.pop(key, None)
    future.set_result(rows)
    return rows


def warm_up() -> None:
    """Load credentials, look up the workspace and open the HTTPS connection before the first
    viewer arrives (seconds otherwise spent on the first page load). Runs no query."""
    try:
        started = time.monotonic()
        workspace_id()
        _call("GET", f"/api/2.0/sql/warehouses/{os.environ['DATABRICKS_WAREHOUSE_ID']}", None)
        log.info("warm-up done in %.1f s", time.monotonic() - started)
    except Exception:
        log.warning("warm-up failed", exc_info=True)


def run_query(name: str, **params: Any) -> list[dict[str, Any]]:
    """Run config query `name` as the viewer, scoped to this workspace. Rows as dicts."""
    viewer, token = _viewer()
    return _cached_query(viewer, token, name, params)


def remember(name: str, rows: list[dict[str, Any]], **params: Any) -> None:
    """Store rows for query `name` that the current viewer already got another way."""
    viewer, _ = _viewer()
    with _lock:
        _results[(viewer, name, tuple(sorted(params.items())))] = (time.monotonic(), rows)


def prefetch(name: str, **params: Any) -> None:
    """Start `name` for the current viewer in the background, so a page they're likely to open
    next is already cached. Errors are ignored here; the page reports them when it asks."""
    viewer, token = _viewer()

    def run() -> None:
        try:
            _cached_query(viewer, token, name, params)
        except Exception:
            log.info("prefetch of %s failed", name, exc_info=True)

    _pool.submit(run)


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


def job_details(job_ids: list[str]) -> dict[str, tuple[str, str | None]]:
    """As the app's service principal: (name, owner) of jobs, for jobs that ran but aren't in
    system.lakeflow.jobs yet. Jobs the service principal can't see are left out.

    Callers must only pass job ids that came from the viewer's own query results.
    """

    def one(job_id: str) -> tuple[str, str | None] | None:
        with _lock:
            if job_id in _job_details:
                return _job_details[job_id]
        try:
            job = _app_client().jobs.get(int(job_id))
        except Exception:
            log.info("no details for job %s", job_id, exc_info=True)
            return None
        settings = job.settings
        run_as = job.run_as_user_name or (settings.run_as.user_name if settings and settings.run_as else None)
        value = ((settings.name if settings else None) or f"job {job_id}", run_as or job.creator_user_name)
        with _lock:
            _job_details[job_id] = value
        return value

    ids = list(dict.fromkeys(job_ids))
    return {i: v for i, v in zip(ids, _pool.map(one, ids)) if v is not None}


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
