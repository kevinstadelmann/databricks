"""Pipeline Monitor (Dash): health, failures, run history and outputs of the workspace's jobs.

Dash port of apps/pipeline-monitor (AppKit) for comparison. Same SQL (queries/), same
identity model (see backend.py), same pages:
  /              jobs overview: KPIs, runs by outcome, jobs, recent failures with error messages
  /outputs       tables written by jobs (Unity Catalog lineage)
  /jobs/<id>     one job: run history, durations, output/input tables
Filters live in the URL (?window=168&name=etl&owner=…&tag=team=x&status=FAILED).
"""

from __future__ import annotations

import os
import threading
from typing import Any
from urllib.parse import parse_qs, urlencode

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import ALL, Dash, Input, Output, State, callback, ctx, dcc, html, no_update

import backend
from formatting import fmt_ago, fmt_count, fmt_datetime, fmt_duration, fmt_percent, to_bool, to_number

WINDOWS = [(24, "24 h"), (168, "7 days"), (720, "30 days")]
DEFAULT_WINDOW = 24
# Job run result states as documented for system.lakeflow.job_run_timeline, plus RUNNING.
RUN_STATUSES = [
    ("SUCCEEDED", "Succeeded"),
    ("FAILED", "Failed"),
    ("ERROR", "Error"),
    ("TIMED_OUT", "Timed out"),
    ("CANCELLED", "Cancelled"),
    ("SKIPPED", "Skipped"),
    ("BLOCKED", "Blocked"),
    ("RUNNING", "Running"),
]
# Bootstrap semantic colors; charts render on a canvas and can't read CSS variables.
COLORS = {"succeeded": "#198754", "failed": "#dc3545", "other": "#6c757d", "duration": "#0d6efd"}

app = Dash(
    __name__,
    external_stylesheets=[dbc.themes.BOOTSTRAP, dbc.icons.BOOTSTRAP],
    title="Pipeline Monitor",
    suppress_callback_exceptions=True,  # page components are created by the router
)
server = app.server
if os.environ.get("DATABRICKS_WAREHOUSE_ID"):  # i.e. running as the app, not imported by tests
    threading.Thread(target=backend.warm_up, daemon=True).start()


# --------------------------------------------------------------------------- filters / URL


def parse_filters(search: str | None) -> dict[str, Any]:
    q = {k: v[0] for k, v in parse_qs((search or "").lstrip("?")).items()}
    window = int(q["window"]) if q.get("window", "").isdigit() else DEFAULT_WINDOW
    status = q.get("status", "all")
    return {
        "window": window if window in dict(WINDOWS) else DEFAULT_WINDOW,
        "name": q.get("name", ""),
        "owner": q.get("owner", "all"),
        "tag": q.get("tag", ""),
        "status": status if status in dict(RUN_STATUSES) else "all",
    }


def build_search(window: Any, name: Any, owner: Any, tag: Any, status: Any) -> str:
    q = {}
    if window and int(window) != DEFAULT_WINDOW:
        q["window"] = int(window)
    if name:
        q["name"] = name
    if owner and owner != "all":
        q["owner"] = owner
    if tag:
        q["tag"] = tag
    if status and status != "all":
        q["status"] = status
    return f"?{urlencode(q)}" if q else ""


def query_params(window: Any, name: Any, owner: Any, tag: Any) -> dict[str, Any]:
    return {
        "window_hours": int(window or DEFAULT_WINDOW),
        "name_filter": (name or "").strip(),
        "owner": owner or "all",
        "tag": (tag or "").strip(),
    }


def window_label(window: Any) -> str:
    return dict(WINDOWS).get(int(window or DEFAULT_WINDOW), "")


# --------------------------------------------------------------------------- small components


def status_badge(status: str | None) -> dbc.Badge:
    s = (status or "").lower()
    if s in ("succeeded", "success", "succeeded_with_failures"):
        color = "success"
    elif s in ("failed", "error", "timed_out"):
        color = "danger"
    elif s == "running":
        color = "warning"
    else:
        color = "secondary"
    return dbc.Badge((s or "no runs").replace("_", " "), color=color, className="me-1")


def ext_link(href: str, text: Any) -> Any:
    if not href:
        return text
    return html.A([text, html.I(className="bi bi-box-arrow-up-right ms-1 small")], href=href, target="_blank", rel="noopener noreferrer")


def run_url(job_id: Any, run_id: Any) -> str:
    return f"{backend.workspace_url()}/jobs/{job_id}/runs/{run_id}"


def job_url(job_id: Any) -> str:
    return f"{backend.workspace_url()}/jobs/{job_id}"


def table_url(name: str) -> str:
    return f"{backend.workspace_url()}/explore/data/{name.replace('.', '/')}"


def kpi(title: str, id_: str, detail_id: str) -> dbc.Col:
    return dbc.Col(
        dbc.Card(
            dbc.CardBody(
                [
                    html.Div(title, className="text-body-secondary small"),
                    dcc.Loading(html.Div("–", id=id_, className="fs-2 fw-semibold"), type="dot"),
                    html.Div(id=detail_id, className="text-body-secondary small"),
                ]
            ),
            className="h-100",
        ),
        md=3,
        sm=6,
        className="mb-3",
    )


def card(title: str, description: Any, body: Any) -> dbc.Card:
    return dbc.Card(
        dbc.CardBody([html.H5(title, className="mb-1"), html.P(description, className="text-body-secondary small"), body]),
        className="mb-4",
    )


def query_error(err: Exception) -> dbc.Alert:
    text = str(err)
    if isinstance(err, backend.NotAuthenticated):
        return dbc.Alert(text, color="danger")
    if any(w in text.lower() for w in ("permission", "insufficient", "not authorized", "does not have")):
        return dbc.Alert(
            [
                html.Strong("You have no access to system tables. "),
                (
                    "The app shows data with your own permissions. Ask a metastore admin for SELECT on "
                    "system.lakeflow and system.access (scripts/grant_system_tables.sh)."
                ),
            ],
            color="danger",
        )
    return dbc.Alert(f"Query failed: {text[:300]}", color="danger")


def empty(text: str) -> html.P:
    return html.P(text, className="text-body-secondary text-center py-4 mb-0")


NEW_JOB_NOTE = (
    "Not in system.lakeflow.jobs yet: that table lags hours behind the runs. Name and owner come "
    "from the Jobs API; schedule and tags appear once the table catches up."
)


def with_job_details(rows: list[dict[str, Any]], flag: str = "in_jobs_table", name_key: str = "job_name", owner_key: str | None = "owner"):
    """Fill in name and owner of jobs that ran but aren't in system.lakeflow.jobs yet (Jobs API,
    as the app). Only job ids from the viewer's own query results are looked up."""
    missing = [str(r["job_id"]) for r in rows if r.get(flag) is False]
    if not missing:
        return rows
    details = backend.job_details(missing)
    out = []
    for r in rows:
        found = details.get(str(r["job_id"])) if r.get(flag) is False else None
        if found:
            r = {**r, name_key: found[0]}  # copy: rows are shared through the cache
            if owner_key:
                r[owner_key] = found[1]
        out.append(r)
    return out


def new_job_badge(row: dict[str, Any], flag: str = "in_jobs_table") -> Any:
    if row.get(flag) is not False:
        return None
    return dbc.Badge("new", color="info", pill=True, className="ms-2 align-middle", title=NEW_JOB_NOTE)


def window_buttons(id_: str, value: int) -> dbc.RadioItems:
    return dbc.RadioItems(
        id=id_,
        options=[{"label": label, "value": hours} for hours, label in WINDOWS],
        value=value,
        className="btn-group",
        inputClassName="btn-check",
        labelClassName="btn btn-outline-secondary btn-sm",
        labelCheckedClassName="active",
    )


def filter_bar(f: dict[str, Any], show_status: bool = True) -> dbc.Row:
    def field(label: str, control: Any, width: str = "auto", style: dict | None = None) -> dbc.Col:
        return dbc.Col([dbc.Label(label, className="small fw-semibold mb-1"), control], width=width, style=style)

    return dbc.Row(
        [
            field("Window", window_buttons("f-window", f["window"])),
            field("Job name contains", dbc.Input(id="f-name", value=f["name"], placeholder="e.g. etl, dbt", debounce=True, size="sm")),
            field(
                "Owner",
                dcc.Dropdown(
                    id="f-owner",
                    value=f["owner"],
                    options=[{"label": "All owners", "value": "all"}]
                    + ([{"label": f["owner"], "value": f["owner"]}] if f["owner"] != "all" else []),
                    clearable=False,
                ),
                style={"minWidth": "16rem"},
            ),
            # kept in the layout on every page so the URL callback always has all inputs
            field(
                "Run status",
                dcc.Dropdown(
                    id="f-status",
                    value=f["status"],
                    options=[{"label": "All statuses", "value": "all"}] + [{"label": l, "value": v} for v, l in RUN_STATUSES],
                    clearable=False,
                ),
                style={"minWidth": "11rem"} if show_status else {"display": "none"},
            ),
            field("Job tag", dbc.Input(id="f-tag", value=f["tag"], placeholder="team or team=finance", debounce=True, size="sm")),
        ],
        className="g-3 align-items-end mb-4",
    )


# --------------------------------------------------------------------------- layout / routing

# Brand left, page navigation centered: a three-column grid keeps the links in the middle
# of the screen whatever the brand's width.
navbar = dbc.Navbar(
    dbc.Container(
        [
            dbc.NavbarBrand(
                [
                    html.I(className="bi bi-activity me-2 text-primary"),
                    "Pipeline Monitor ",
                    dbc.Badge("Dash", color="secondary", className="ms-1"),
                ],
            ),
            dbc.Nav(
                [
                    dbc.NavLink([html.I(className="bi bi-list-check me-2"), "Jobs"], id="nav-jobs", href="/", active="exact"),
                    dbc.NavLink([html.I(className="bi bi-table me-2"), "Outputs"], id="nav-outputs", href="/outputs", active="exact"),
                ],
                pills=True,
                className="nav-main gap-1 flex-row",
            ),
            html.Div(),
        ],
        fluid=True,
        className="navbar-grid",
    ),
    color=None,
    className="border-bottom mb-2 bg-body-tertiary",
)

app.layout = html.Div(
    [
        dcc.Location(id="url", refresh="callback-nav"),
        navbar,
        dbc.Container(id="page", fluid=True, className="py-3", style={"maxWidth": "1400px"}),
    ]
)


def overview_page(f: dict[str, Any]) -> list[Any]:
    return [
        html.H2(id="ov-headline", children="Workflow health", className="h3"),
        html.P(id="ov-subtitle", className="text-body-secondary small"),
        filter_bar(f),
        dbc.Row(
            [
                kpi("Jobs failing now", "kpi-failing", "kpi-failing-d"),
                kpi("Success rate", "kpi-rate", "kpi-rate-d"),
                kpi("Failed runs", "kpi-failed", "kpi-failed-d"),
                kpi("Jobs", "kpi-jobs", "kpi-jobs-d"),
            ]
        ),
        card("Runs by outcome", html.Span(id="timeline-desc"), dcc.Loading(html.Div(id="timeline"))),
        card("Jobs", "Failing jobs first. Click a job for its run history and output tables.", dcc.Loading(html.Div(id="jobs-table"))),
        card(
            "Recent failures",
            html.Span(id="failures-desc"),
            dcc.Loading(html.Div(id="failures-table")),
        ),
    ]


def outputs_page(f: dict[str, Any]) -> list[Any]:
    return [
        html.H2("Job outputs", className="h3"),
        html.P(
            "Tables written by jobs, from Unity Catalog lineage (system.access.table_lineage). Jobs that only write "
            "files, such as raw data into volumes, are not listed.",
            className="text-body-secondary small",
        ),
        filter_bar(f, show_status=False),
        card(
            "Tables written",
            "Most recently written first. Older than 26 h is amber, older than 48 h red.",
            dcc.Loading(html.Div(id="outputs-table")),
        ),
    ]


def job_page(job_id: str, f: dict[str, Any]) -> list[Any]:
    return [
        dcc.Store(id="job-id", data=job_id),
        dcc.Link([html.I(className="bi bi-arrow-left me-1"), "All jobs"], id="job-back", href="/", className="small text-body-secondary"),
        dcc.Loading(html.Div(id="job-header", className="my-3")),
        html.Div(window_buttons("j-window", f["window"]), className="mb-3"),
        dbc.Row(
            [
                kpi("Last run", "jk-last", "jk-last-d"),
                kpi("Success rate", "jk-rate", "jk-rate-d"),
                kpi("Failed runs", "jk-failed", "jk-failed-d"),
                kpi("Median duration", "jk-median", "jk-median-d"),
            ]
        ),
        dbc.Tabs(
            [
                dbc.Tab(dcc.Loading(html.Div(id="job-runs", className="pt-3")), label="Runs", tab_id="runs"),
                dbc.Tab(dcc.Loading(html.Div(id="job-outputs", className="pt-3")), label="Output tables", tab_id="outputs"),
                dbc.Tab(dcc.Loading(html.Div(id="job-inputs", className="pt-3")), label="Input tables", tab_id="inputs"),
            ],
            active_tab="runs",
        ),
    ]


@callback(Output("page", "children"), Input("url", "pathname"), State("url", "search"))
def route(pathname: str, search: str):
    f = parse_filters(search)
    if pathname == "/outputs":
        return outputs_page(f)
    if pathname and pathname.startswith("/jobs/") and pathname.removeprefix("/jobs/").isdigit():
        return job_page(pathname.removeprefix("/jobs/"), f)
    return overview_page(f)


@callback(
    Output("url", "search"),
    Input("f-window", "value"),
    Input("f-name", "value"),
    Input("f-owner", "value"),
    Input("f-tag", "value"),
    Input("f-status", "value"),
    State("url", "search"),
    prevent_initial_call=True,
)
def filters_to_url(window, name, owner, tag, status, current):
    new = build_search(window, name, owner, tag, status)
    return no_update if new == (current or "") else new


@callback(
    Output("url", "search", allow_duplicate=True),
    Input("j-window", "value"),
    State("url", "search"),
    prevent_initial_call=True,
)
def job_window_to_url(window, current):
    f = parse_filters(current)
    new = build_search(window, f["name"], f["owner"], f["tag"], f["status"])
    return no_update if new == (current or "") else new


@callback(Output("nav-jobs", "href"), Output("nav-outputs", "href"), Input("url", "search"))
def keep_filters_in_nav(search):
    return f"/{search or ''}", f"/outputs{search or ''}"


# Owner options load after the page's main data, so the (small) owners query doesn't compete
# with it for the warehouse. Without filters the overview already has every job's owner.
def _owner_options() -> list[dict[str, str]]:
    options = [{"label": "All owners", "value": "all"}]
    try:
        options += [{"label": r["owner"], "value": r["owner"]} for r in backend.run_query("owners")]
    except Exception:
        server.logger.warning("could not load owners", exc_info=True)
    return options


@callback(Output("f-owner", "options", allow_duplicate=True), Input("jobs-table", "children"), prevent_initial_call=True)
def owner_options_overview(_):
    return _owner_options()


@callback(Output("f-owner", "options", allow_duplicate=True), Input("outputs-table", "children"), prevent_initial_call=True)
def owner_options_outputs(_):
    return _owner_options()


# --------------------------------------------------------------------------- overview

FILTER_INPUTS = [
    Input("f-window", "value"),
    Input("f-name", "value"),
    Input("f-owner", "value"),
    Input("f-tag", "value"),
    Input("f-status", "value"),
]


def _tone(rate: float | None) -> str:
    if rate is None:
        return ""
    return "text-danger" if rate < 0.9 else "text-warning" if rate < 0.99 else "text-success"


@callback(
    Output("ov-headline", "children"),
    Output("ov-subtitle", "children"),
    Output("kpi-failing", "children"),
    Output("kpi-failing", "className"),
    Output("kpi-failing-d", "children"),
    Output("kpi-rate", "children"),
    Output("kpi-rate", "className"),
    Output("kpi-rate-d", "children"),
    Output("kpi-failed", "children"),
    Output("kpi-failed", "className"),
    Output("kpi-failed-d", "children"),
    Output("kpi-jobs", "children"),
    Output("kpi-jobs-d", "children"),
    Output("jobs-table", "children"),
    *FILTER_INPUTS,
)
def overview_jobs(window, name, owner, tag, status):
    label = window_label(window)
    status_label = dict(RUN_STATUSES).get(status)
    subtitle = (
        f"Lakeflow jobs in this workspace, last {label}"
        + (f" · only runs with status {status_label.lower()}" if status_label else "")
        + ". Source: system.lakeflow"
    )
    try:
        rows = backend.run_query("jobs_overview", **query_params(window, name, owner, tag), run_status=status or "all")
        rows = with_job_details(rows)
    except Exception as e:  # noqa: BLE001
        dash = "–"
        return (
            "Workflow health",
            subtitle,
            dash,
            "fs-2 fw-semibold",
            "",
            dash,
            "fs-2 fw-semibold",
            "",
            dash,
            "fs-2 fw-semibold",
            "",
            dash,
            "",
            query_error(e),
        )
    # The overview's own queries are done or running: warm the Outputs page for this viewer.
    backend.prefetch("table_outputs", **query_params(window, name, owner, tag))
    if not (name or tag) and owner in (None, "all") and status in (None, "all"):
        # unfiltered, these rows hold every job, so the owner list needs no query of its own
        backend.remember("owners", [{"owner": o} for o in sorted({r["owner"] for r in rows if r["owner"]})])

    # Headline numbers summed from the per-job rows (one warehouse query fewer).
    total = lambda k: sum(to_number(r[k]) or 0 for r in rows)
    succeeded, failed = total("succeeded"), total("failed")
    rate = succeeded / (succeeded + failed) if succeeded + failed else None
    failing_now = sum(1 for r in rows if r["last_status"] == "failed")
    latest = max((r["last_started_at"] for r in rows if r["last_started_at"]), default=None)
    if latest:
        subtitle += f" · latest run seen {fmt_datetime(latest)} (system tables lag a few minutes)"
    headline = (
        "Workflow health"
        if not rows
        else f"{failing_now} job{'s' if failing_now != 1 else ''} currently failing"
        if failing_now
        else "All jobs healthy on their latest run"
    )
    base = "fs-2 fw-semibold "
    return (
        headline,
        subtitle,
        fmt_count(failing_now),
        base + ("text-danger" if failing_now else "text-success"),
        "Latest run failed",
        fmt_percent(rate),
        base + _tone(rate),
        f"Finished runs, last {label}",
        fmt_count(failed),
        base + ("text-danger" if failed else ""),
        f"of {fmt_count(total('runs'))} runs, last {label}",
        fmt_count(len(rows)),
        f"{fmt_count(total('running'))} running now",
        jobs_table(rows),
    )


def jobs_table(rows: list[dict[str, Any]]) -> Any:
    if not rows:
        return empty("No Lakeflow jobs match the filters. Clear the name, owner, status or tag filter.")
    head = html.Thead(
        html.Tr(
            [
                html.Th("Job"),
                html.Th("Last run"),
                html.Th("Runs", className="text-end"),
                html.Th("Success", className="text-end"),
                html.Th("Median duration", className="text-end"),
                html.Th("Schedule"),
                html.Th("Owner"),
            ]
        )
    )
    body = []
    for r in rows:
        failed = to_number(r["failed"]) or 0
        body.append(
            html.Tr(
                [
                    html.Td([dcc.Link(r["job_name"], href=f"/jobs/{r['job_id']}", className="fw-medium"), new_job_badge(r)]),
                    html.Td(
                        [
                            status_badge(r["last_status"]),
                            ext_link(
                                run_url(r["job_id"], r["last_run_id"]),
                                html.Small(fmt_ago(r["last_started_at"]), className="text-body-secondary"),
                            )
                            if r["last_run_id"]
                            else None,
                        ]
                    ),
                    html.Td(
                        [fmt_count(r["runs"]), html.Span(f" ({fmt_count(failed)} failed)", className="text-danger") if failed else None],
                        className="text-end",
                    ),
                    html.Td(fmt_percent(r["success_rate"]), className="text-end"),
                    html.Td(fmt_duration(r["median_duration_s"]), className="text-end"),
                    html.Td(
                        [
                            html.Code(r["schedule"]) if r["schedule"] else "–",
                            html.Small(" (paused)", className="text-body-secondary") if to_bool(r["paused"]) else None,
                        ],
                        className="small",
                    ),
                    html.Td(r["owner"], className="small text-body-secondary text-truncate", style={"maxWidth": "14rem"}),
                ]
            )
        )
    return dbc.Table([head, html.Tbody(body)], hover=True, responsive=True, size="sm", className="mb-0 align-middle")


@callback(Output("timeline", "children"), Output("timeline-desc", "children"), *FILTER_INPUTS)
def overview_timeline(window, name, owner, tag, status):
    label = window_label(window)
    desc = f"Run starts per {'hour' if int(window or DEFAULT_WINDOW) <= 48 else 'day'}, last {label}"
    try:
        rows = backend.run_query("runs_timeline", **query_params(window, name, owner, tag), run_status=status or "all")
    except Exception as e:  # noqa: BLE001
        return query_error(e), desc
    if not rows:
        return empty("No runs in this window."), desc
    x = [r["period_start"] for r in rows]
    fig = go.Figure(
        [go.Bar(name=k.capitalize(), x=x, y=[r[k] for r in rows], marker_color=COLORS[k]) for k in ("succeeded", "failed", "other")]
    )
    fig.update_layout(
        barmode="stack",
        height=260,
        margin={"l": 30, "r": 10, "t": 10, "b": 30},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"color": "#888"},
        legend={"orientation": "h", "y": -0.25},
        xaxis={"type": "date"},
        yaxis={"gridcolor": "rgba(128,128,128,0.2)"},
    )
    return dcc.Graph(figure=fig, config={"displayModeBar": False}), desc


@callback(Output("failures-table", "children"), Output("failures-desc", "children"), *FILTER_INPUTS)
def overview_failures(window, name, owner, tag, status):
    desc = f"Failed runs in the last {window_label(window)}, newest first (max. 100). Error messages come from the run output of the failed tasks."
    try:
        rows = backend.run_query("recent_failures", **query_params(window, name, owner, tag), run_status=status or "all")
        rows = with_job_details(rows)
    except Exception as e:  # noqa: BLE001
        return query_error(e), desc
    if not rows:
        return empty(f"No job matching the filters failed in the last {window_label(window)}."), desc
    head = html.Thead(
        html.Tr(
            [
                html.Th("Started"),
                html.Th("Job"),
                html.Th("Result"),
                html.Th("Error"),
                html.Th("Duration", className="text-end"),
                html.Th("Run"),
            ]
        )
    )
    body = [
        html.Tr(
            [
                html.Td(fmt_datetime(r["started_at"]), className="text-nowrap small"),
                html.Td(
                    [
                        dcc.Link(r["job_name"], href=f"/jobs/{r['job_id']}"),
                        new_job_badge(r),
                        html.Div(["task ", html.Code(r["failed_tasks"])], className="small text-body-secondary")
                        if r["failed_tasks"]
                        else None,
                    ]
                ),
                html.Td([status_badge(r["result_state"]), html.Div(r["termination_code"], className="small text-body-secondary")]),
                # filled in by load_errors below (Jobs API, a few seconds per run)
                html.Td(
                    dbc.Placeholder(xs=8, size="sm", animation="glow"),
                    id={"type": "run-error", "run": str(r["run_id"])},
                    style={"maxWidth": "36rem"},
                ),
                html.Td(fmt_duration(r["duration_s"]), className="text-end"),
                html.Td(ext_link(run_url(r["job_id"], r["run_id"]), html.Small(r["run_id"]))),
            ],
            className="align-top",
        )
        for r in rows
    ]
    return dbc.Table([head, html.Tbody(body)], responsive=True, size="sm", className="mb-0"), desc


@callback(
    Output({"type": "run-error", "run": ALL}, "children"),
    Input("failures-table", "children"),
    State("f-window", "value"),
    State("f-name", "value"),
    State("f-owner", "value"),
    State("f-tag", "value"),
    State("f-status", "value"),
)
def load_errors(_table, window, name, owner, tag, status):
    wanted = [o["id"]["run"] for o in ctx.outputs_list]
    if not wanted:
        return []
    # Only runs the viewer's own query returned: the run ids in the request are not trusted.
    try:
        visible = {
            str(r["run_id"])
            for r in backend.run_query("recent_failures", **query_params(window, name, owner, tag), run_status=status or "all")
        }
    except Exception:  # noqa: BLE001
        visible = set()
    errors = backend.run_errors([r for r in wanted if r in visible])
    return [error_cell(errors.get(r, "Run not found.")) for r in wanted]


def error_cell(value: Any) -> Any:
    if isinstance(value, str):
        return html.Small(value, className="text-body-secondary")
    if not value:
        return html.Small("No error message", className="text-body-secondary")
    many = len(value) > 1
    return html.Div(
        [
            html.Details(
                [
                    html.Summary(
                        [
                            html.Span(f"{e.task_key}: ", className="text-body-secondary") if many else None,
                            "\n".join(e.summary.splitlines()[:3]),
                        ],
                        className="font-monospace small text-danger",
                        style={"whiteSpace": "pre-line", "cursor": "pointer"},
                    ),
                    html.Pre(
                        e.detail,
                        className="small bg-body-tertiary p-2 rounded mt-2 mb-0",
                        style={"whiteSpace": "pre-wrap", "maxHeight": "20rem"},
                    ),
                ],
                className="mb-1",
            )
            for e in value
        ]
    )


# --------------------------------------------------------------------------- outputs page


@callback(
    Output("outputs-table", "children"),
    Input("f-window", "value"),
    Input("f-name", "value"),
    Input("f-owner", "value"),
    Input("f-tag", "value"),
    State("f-status", "value"),
)
def outputs_table(window, name, owner, tag, status):
    try:
        rows = backend.run_query("table_outputs", **query_params(window, name, owner, tag))
        rows = with_job_details(rows, flag="job_in_jobs_table", name_key="written_by_job", owner_key=None)
    except Exception as e:  # noqa: BLE001
        return query_error(e)
    # Warm the Jobs page for this viewer (it is one click away).
    for query in ("jobs_overview", "runs_timeline", "recent_failures"):
        backend.prefetch(query, **query_params(window, name, owner, tag), run_status=status or "all")
    if not rows:
        return empty(f"No job matching the filters wrote a Unity Catalog table in the last {window_label(window)}.")

    def age_class(hours: Any) -> str:
        h = to_number(hours)
        return "" if h is None else "text-danger" if h > 48 else "text-warning" if h > 26 else ""

    head = html.Thead(
        html.Tr(
            [
                html.Th("Table"),
                html.Th("Type"),
                html.Th("Last written"),
                html.Th("Written by"),
                html.Th("Runs writing", className="text-end"),
            ]
        )
    )
    body = [
        html.Tr(
            [
                html.Td(ext_link(table_url(r["table_name"]), r["table_name"]), className="font-monospace small"),
                html.Td(r["table_type"], className="small text-body-secondary"),
                html.Td(
                    [
                        html.Span(fmt_ago(r["last_written_at"]), title=fmt_datetime(r["last_written_at"])),
                        " ",
                        ext_link(run_url(r["job_id"], r["last_run_id"]), html.Small("run")),
                    ],
                    className=f"text-nowrap {age_class(r['hours_since_write'])}",
                ),
                html.Td([dcc.Link(r["written_by_job"], href=f"/jobs/{r['job_id']}"), new_job_badge(r, "job_in_jobs_table")]),
                html.Td(fmt_count(r["runs_writing"]), className="text-end"),
            ]
        )
        for r in rows
    ]
    return dbc.Table([head, html.Tbody(body)], hover=True, responsive=True, size="sm", className="mb-0")


# --------------------------------------------------------------------------- job page

FAILED_STATES = {"FAILED", "ERROR", "TIMED_OUT"}
SUCCEEDED_STATES = {"SUCCEEDED", "SUCCEEDED_WITH_FAILURES"}


@callback(Output("job-header", "children"), Output("job-back", "href"), Input("job-id", "data"), State("url", "search"))
def job_header(job_id, search):
    back = f"/{search or ''}"
    try:
        rows = backend.run_query("job_info", job_id=job_id)
    except Exception as e:  # noqa: BLE001
        return query_error(e), back
    if not rows:
        return new_job_header(job_id, parse_filters(search)["window"]), back
    j = rows[0]
    meta = [f"Owner {j['owner']} · ", html.Code(j["cron"]) if j["cron"] else (j["trigger_type"] or "manual")]
    if j["timezone"]:
        meta.append(f" ({j['timezone']})")
    if to_bool(j["paused"]):
        meta.append(" · paused")
    if j["deployment_kind"]:
        meta.append(f" · deployed via {j['deployment_kind'].lower()}")
    if j["delete_time"]:
        meta.append(" · deleted")
    if j["tags"]:
        meta += [" · tags ", html.Code(j["tags"])]
    return [
        html.H2(ext_link(job_url(j["job_id"]), j["job_name"]), className="h3"),
        html.P(j["description"], className="mb-1") if j["description"] else None,
        html.P(meta, className="small text-body-secondary"),
    ], back


def new_job_header(job_id: str, window: int) -> Any:
    """Header for a job that isn't in system.lakeflow.jobs (yet). Shown only if the viewer can
    see runs of it; the job_runs query is the same one the runs tab uses (cached, shared)."""
    try:
        runs = backend.run_query("job_runs", job_id=job_id, window_hours=window)
    except Exception as e:  # noqa: BLE001
        return query_error(e)
    if not runs:
        return html.P(f"Job {job_id} was not found in this workspace.", className="text-body-secondary")
    name, owner = backend.job_details([job_id]).get(job_id, (f"job {job_id}", None))
    return [
        html.H2([ext_link(job_url(job_id), name), new_job_badge({"in_jobs_table": False})], className="h3"),
        html.P(([f"Owner {owner} · "] if owner else []) + [NEW_JOB_NOTE], className="small text-body-secondary"),
    ]


@callback(
    Output("jk-last", "children"),
    Output("jk-last-d", "children"),
    Output("jk-rate", "children"),
    Output("jk-rate", "className"),
    Output("jk-rate-d", "children"),
    Output("jk-failed", "children"),
    Output("jk-failed", "className"),
    Output("jk-failed-d", "children"),
    Output("jk-median", "children"),
    Output("jk-median-d", "children"),
    Output("job-runs", "children"),
    Input("j-window", "value"),
    State("job-id", "data"),
)
def job_runs(window, job_id):
    label = window_label(window)
    try:
        rows = backend.run_query("job_runs", job_id=job_id, window_hours=int(window or DEFAULT_WINDOW))
    except Exception as e:  # noqa: BLE001
        return ("–", "", "–", "fs-2 fw-semibold", "", "–", "fs-2 fw-semibold", "", "–", "", query_error(e))
    finished = [r for r in rows if r["result_state"] in FAILED_STATES | SUCCEEDED_STATES]
    failed = sum(1 for r in finished if r["result_state"] in FAILED_STATES)
    rate = (len(finished) - failed) / len(finished) if finished else None
    durations = sorted(d for d in (to_number(r["duration_s"]) for r in finished) if d is not None)
    median = durations[len(durations) // 2] if durations else None
    base = "fs-2 fw-semibold "

    content: list[Any] = []
    series = [r for r in reversed(rows) if r["result_state"] != "RUNNING"]
    if len(series) > 1:
        fig = go.Figure(
            go.Bar(
                x=[r["started_at"] for r in series],
                y=[to_number(r["duration_s"]) or 0 for r in series],
                marker_color=COLORS["duration"],
                name="Duration (s)",
            )
        )
        fig.update_layout(
            height=220,
            margin={"l": 30, "r": 10, "t": 10, "b": 30},
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font={"color": "#888"},
            xaxis={"type": "date"},
            yaxis={"title": "seconds", "gridcolor": "rgba(128,128,128,0.2)"},
        )
        content.append(
            card("Run duration", "Seconds per finished run, oldest to newest", dcc.Graph(figure=fig, config={"displayModeBar": False}))
        )
    if rows:
        head = html.Thead(
            html.Tr([html.Th("Started"), html.Th("Result"), html.Th("Trigger"), html.Th("Duration", className="text-end"), html.Th("Run")])
        )
        body = [
            html.Tr(
                [
                    html.Td(fmt_datetime(r["started_at"]), className="text-nowrap"),
                    html.Td(
                        [
                            status_badge(r["result_state"]),
                            html.Small(r["termination_code"], className="text-body-secondary")
                            if r["termination_code"] not in (None, "SUCCESS")
                            else None,
                        ]
                    ),
                    html.Td(r["trigger_type"], className="small text-body-secondary"),
                    html.Td(fmt_duration(r["duration_s"]), className="text-end"),
                    html.Td(ext_link(run_url(job_id, r["run_id"]), html.Small(r["run_id"]))),
                ]
            )
            for r in rows
        ]
        content.append(
            card(
                "Run history",
                f"Newest first, last {label} (max. 500)",
                dbc.Table([head, html.Tbody(body)], size="sm", responsive=True, className="mb-0"),
            )
        )
    else:
        content.append(empty(f"This job did not run in the last {label}."))

    return (
        status_badge(rows[0]["result_state"]) if rows else "–",
        fmt_ago(rows[0]["started_at"]) if rows else f"No runs in the last {label}",
        fmt_percent(rate),
        base + _tone(rate),
        f"{len(finished)} finished runs, last {label}",
        fmt_count(failed),
        base + ("text-danger" if failed else ""),
        f"last {label}",
        fmt_duration(median),
        f"max {fmt_duration(durations[-1] if durations else None)}",
        content,
    )


@callback(Output("job-outputs", "children"), Output("job-inputs", "children"), Input("j-window", "value"), State("job-id", "data"))
def job_lineage(window, job_id):
    try:
        rows = backend.run_query("job_lineage", job_id=job_id, window_hours=int(window or DEFAULT_WINDOW))
    except Exception as e:  # noqa: BLE001
        return query_error(e), query_error(e)

    def table(direction: str) -> Any:
        subset = [r for r in rows if r["direction"] == direction]
        if not subset:
            return empty(
                "This job wrote no Unity Catalog tables in this window. Crawlers that write files to volumes show no output here."
                if direction == "output"
                else "This job read no Unity Catalog tables in this window."
            )
        head = html.Thead(
            html.Tr(
                [
                    html.Th("Table"),
                    html.Th("Type"),
                    html.Th("Last " + ("written" if direction == "output" else "read")),
                    html.Th("Runs", className="text-end"),
                ]
            )
        )
        body = [
            html.Tr(
                [
                    html.Td(ext_link(table_url(r["table_name"]), r["table_name"]), className="font-monospace small"),
                    html.Td(r["table_type"], className="small text-body-secondary"),
                    html.Td(fmt_ago(r["last_event_at"]), title=fmt_datetime(r["last_event_at"])),
                    html.Td(fmt_count(r["runs"]), className="text-end"),
                ]
            )
            for r in subset
        ]
        note = html.P("From Unity Catalog lineage. File writes (e.g. to volumes) are not captured.", className="small text-body-secondary")
        return [note, dbc.Table([head, html.Tbody(body)], size="sm", responsive=True, hover=True, className="mb-0")]

    return table("output"), table("input")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("DATABRICKS_APP_PORT", "8000")), debug=os.environ.get("LOCAL_DEV") == "1")
