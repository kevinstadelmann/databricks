# Pipeline Monitor (Dash)

Python / [Dash](https://dash.plotly.com/) version of [`../pipeline-monitor`](../pipeline-monitor) (AppKit), built
to compare the two stacks. Same pages, same SQL, same identity model:

- **Jobs** (`/`): KPIs, runs by outcome, jobs table (failing first), recent failures with the parsed error message
- **Outputs** (`/outputs`): Unity Catalog tables written by jobs, with freshness
- **Job** (`/jobs/<id>`): run history, durations, output and input tables

Filters (window, job name, owner, run status, job tag) live in the URL, so a filtered view can be shared as a link.

## Who sees what

| What | Runs as | Needs |
| --- | --- | --- |
| All system-table queries (`queries/*.sql`) | the **viewer** (forwarded user token, `sql` user API scope) | viewer: `SELECT` on `system.lakeflow` and `system.access.table_lineage` (`scripts/grant_system_tables.sh`) |
| Error messages of failed runs (Jobs API) | the app's **service principal** | SP: `CAN_VIEW` on the jobs (`scripts/grant_job_view.sh`, or `permissions` in the job's bundle) |

The app never falls back to its own identity for queries: deployed, a request without a user token is refused. Error
messages are only loaded for runs that the viewer's own `recent_failures` query returned; run ids sent by the
browser are not trusted.

## How fresh the data is

| Source | Delay |
| --- | --- |
| `system.lakeflow.job_run_timeline` (runs, outcomes) | ~5 minutes |
| `system.lakeflow.jobs` (names, owners, tags, schedules) | hours |
| `system.access.table_lineage` (Outputs) | minutes to hours |
| Jobs API (error messages, names of new jobs) | real time |

A new job's runs show up within minutes, before the jobs table knows the job. Such jobs are marked
**new**; their name and owner come from the Jobs API (as the app's service principal, needs
CAN_VIEW), schedule and tags appear once `system.lakeflow.jobs` catches up. With a name, owner or
tag filter set they are left out, as there is nothing to match yet.

## Install in any workspace

```bash
databricks bundle deploy --profile <PROFILE> \
  --var sql_warehouse_id=<WAREHOUSE_ID> --var app_name=<team>-pipeline-monitor-dash
databricks bundle run app --profile <PROFILE> --var sql_warehouse_id=<WAREHOUSE_ID> --var app_name=<…>

scripts/grant_system_tables.sh <group-of-viewers> <PROFILE>   # as a metastore admin
scripts/grant_job_view.sh <app-name> <PROFILE> [job-name-filter]
```

Nothing is workspace-specific: the workspace comes from the CLI profile, the workspace id is looked up at runtime
and passed to the queries as `:workspaceId`.

## Local development

```bash
uv venv --python 3.11 .venv && uv pip install --python .venv/bin/python -r requirements.txt pytest
LOCAL_DEV=1 DATABRICKS_CONFIG_PROFILE=<PROFILE> DATABRICKS_WAREHOUSE_ID=<WAREHOUSE_ID> .venv/bin/python app.py
.venv/bin/python -m pytest          # error parser, formatting, cache, statement API types
uvx ruff check . && uvx ruff format --check .
```

`LOCAL_DEV=1` runs the queries with your CLI profile (there is no forwarded user token locally) and turns on Dash
debug mode. Never set it in `app.yaml`.

## Structure

```
app.py            layout, routing, filters (URL), all callbacks
backend.py        queries as the viewer (statement API), per-viewer cache, prefetch, run errors as the SP
run_errors.py     error message from run output (dbt logs, Python traces, …): port of server/run-errors.ts
formatting.py     numbers, durations, times
queries/          system-table SQL; started as a copy of the AppKit app's queries, now maintained here
assets/           dark mode (follows the browser) and dropdown styles
app.yaml          gunicorn, 1 worker × 8 threads; warehouse id from the app resource
databricks.yml    portable bundle: app, `sql` user scope, warehouse CAN_USE
```

## Performance notes

On a small warehouse, a system-table query costs a few seconds, mostly planning. The app keeps
waiting to a minimum:

- Queries go through the SQL Statement Execution API (REST), like AppKit. The Python SQL connector
  opens a warehouse session per connection (~5 s), which made the first load ~3× slower.
- At startup the app loads its credentials, looks up the workspace and opens the HTTPS connection
  (`backend.warm_up`), so the first viewer doesn't pay for that.
- Results are cached per viewer. Up to 10 minutes old they're served as they are. Up to an hour
  old they're served at once and refreshed in the background. Identical queries that are already
  running are shared, not repeated.
- After the overview loads, the Outputs page is prefetched, and the other way round, so switching
  pages is instant.
- The owner list loads after the page's main data. Without filters it is taken from the overview
  and needs no query of its own.
- Each query's duration is logged (`query <name>: <rows> rows in <s> s`; see `databricks apps logs`).
