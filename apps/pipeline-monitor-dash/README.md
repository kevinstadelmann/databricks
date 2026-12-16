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
.venv/bin/python -m pytest          # error parser, formatting, queries in sync with the AppKit app
uvx ruff check . && uvx ruff format --check .
```

`LOCAL_DEV=1` runs the queries with your CLI profile (there is no forwarded user token locally) and turns on Dash
debug mode. Never set it in `app.yaml`.

## Structure

```
app.py            layout, routing, filters (URL), all callbacks
backend.py        queries as the viewer, connection reuse, per-viewer cache, run errors as the SP
run_errors.py     error message from run output (dbt logs, Python traces, …): port of server/run-errors.ts
formatting.py     numbers, durations, times
queries/          copy of ../pipeline-monitor/config/queries/*.obo.sql (scripts/sync_queries.sh, checked by a test)
assets/           dark mode (follows the browser) and dropdown styles
app.yaml          gunicorn, 1 worker × 8 threads; warehouse id from the app resource
databricks.yml    portable bundle: app, `sql` user scope, warehouse CAN_USE
```

## Performance notes

- Opening a warehouse session takes ~5 s and closing it ~3 s, so `backend.py` keeps idle connections per viewer
  (15 min) and reuses them.
- Results are cached per viewer for 5 minutes (system tables refresh every few minutes anyway); error messages for
  24 h (a finished run doesn't change).
- The overview fires its 4 queries in parallel (one Dash callback each). On a small warehouse the first load of a
  viewer takes ~1 min; after that, ~10–15 s for a new filter and instant for cached ones.
