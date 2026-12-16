# Pipeline Monitor

A read-only Databricks App that shows the health of **all Lakeflow jobs in the workspace it is deployed to**, and what they produce:

- **Jobs:** jobs failing on their latest run, success rate, failed runs, runs by outcome over time, and a jobs table with the failing ones first.
- **Recent failures:** each failed run with its result, the failed tasks, **the error message** (parsed from the task's run output: dbt log, Python exception or error text; expandable to a longer excerpt) and a link to the run in Databricks.
- **Job detail:** run history, the duration trend, and the tables the job wrote (outputs) and read (inputs).
- **Outputs:** every Unity Catalog table written by a job, and how long ago it was last written. Stale tables are highlighted.

Teams narrow the view with filters for time window, job name, owner, run status (succeeded, failed, error, timed out, cancelled, skipped, blocked, running) and job tag (`team` or `team=finance`). Filters live in the URL, so a team can bookmark its own view.

Built with [AppKit](https://developers.databricks.com/docs/appkit/v0/) (React + TypeScript) and the analytics plugin.

## How it works, and why it runs on any workspace

All data comes from **Databricks system tables**, queried on a SQL warehouse:

| Data                                          | System table                            |
| --------------------------------------------- | --------------------------------------- |
| Job definitions (name, owner, schedule, tags) | `system.lakeflow.jobs`                  |
| Runs and outcomes                             | `system.lakeflow.job_run_timeline`      |
| Failed tasks                                  | `system.lakeflow.job_task_run_timeline` |
| Output and input tables                       | `system.access.table_lineage`           |

Each query is filtered to the current workspace with AppKit's server-injected `:workspaceId`. Nothing is hard-coded: no workspace URL, warehouse, catalog or job IDs. The queries are in `config/queries/` and documented in `config/QUERIES.md`.

Limitations:

- System tables lag behind real time, usually by a few minutes. The overview shows how fresh the data is.
- Lineage only captures **table** reads and writes. A job that writes files, such as a crawler loading JSON into a volume, has runs but no output tables.
- The app is read-only. It cannot trigger, cancel or edit jobs.

## Install on a workspace

Prerequisites: Databricks CLI ≥ 0.250 authenticated to the workspace (`databricks auth login`), Node.js 22+ and pnpm, a SQL warehouse, and system schemas `lakeflow` and `access` enabled.

```bash
pnpm install

# 1. Pick a warehouse
databricks warehouses list --profile <PROFILE>

# 2. Deploy (choose a unique app name per team, max 30 chars)
databricks bundle deploy --profile <PROFILE> \
  --var sql_warehouse_id=<WAREHOUSE_ID> \
  --var app_name=<team>-pipeline-monitor
databricks bundle run app --profile <PROFILE> \
  --var sql_warehouse_id=<WAREHOUSE_ID> --var app_name=<team>-pipeline-monitor

# 3. Open it
databricks apps get <team>-pipeline-monitor --profile <PROFILE> -o json   # "url"
```

Instead of `--var`, you can export `BUNDLE_VAR_sql_warehouse_id` and `BUNDLE_VAR_app_name`.

**Who sees what:** every query runs **as the person viewing the app** (on-behalf-of user, `*.obo.sql` + the `sql` user API scope). Error messages of failed runs are the one exception, see below. The app's service principal has no access to system tables, so each viewer sees exactly what their own permissions allow. Viewers need:

- `CAN_USE` on the app and on the SQL warehouse
- read access to `system.lakeflow` and `system.access`. Account admins have it. For everyone else, a metastore admin runs once per group:

  ```bash
  scripts/grant_system_tables.sh <group> <PROFILE>
  ```

  On Databricks Free Edition these grants are not possible, so only account admins (the workspace owner) can use the app there.

Viewers without access get an in-app message explaining which grant they need.

The deploy build doesn't run queries against the warehouse. It uses the committed query types in `shared/appkit-types/`. After changing a query, run `pnpm run typegen` locally and commit the result.

### Error messages of failed runs

The system tables only have result and termination codes. The actual message, such as the dbt
error, a Python exception or the task's error text, comes from the Jobs API run output.
Databricks Apps cannot call the Jobs API on behalf of the viewer (there is no `jobs` user
API scope), so the app's **service principal** reads it. That needs `CAN_VIEW` on the jobs:

- Jobs from a bundle: add to the job's `permissions`
  `- service_principal_name: <app service principal id>` with `level: CAN_VIEW`
  (`databricks apps get <app> -o json` shows `service_principal_client_id`).
- Other jobs: `scripts/grant_job_view.sh <app-name> <PROFILE> [job-name-substring]`

The app only shows a message if the viewer can see that run in the system tables. The app
checks this as the viewer before reading the run output. Without the grant, the error
column says the app needs `CAN_VIEW` on the job; everything else keeps working.

## Local development

```bash
cp .env.example .env            # set DATABRICKS_CONFIG_PROFILE / DATABRICKS_HOST and DATABRICKS_WAREHOUSE_ID
pnpm install
pnpm run dev                    # http://localhost:8000, hot reload
```

Locally, the queries run with your own credentials.

```bash
pnpm run typegen      # regenerate query result types after changing config/queries/*.sql
pnpm run typecheck
pnpm run lint && pnpm run lint:ast-grep
pnpm run test         # unit tests (vitest)
databricks apps validate --profile <PROFILE>
```

## Project structure

```
config/queries/          SQL (one file = one query key); all scoped by :workspaceId
config/QUERIES.md        query and filter parameter reference
server/server.ts         AppKit server: analytics plugin, /api/config (workspace URL), /api/runs/:id/errors
server/run-errors.ts     extracts the error message from a failed task's run output
client/src/pages/        OverviewPage (Jobs), OutputsPage, JobPage
client/src/components/   FilterBar, Kpi, StatusBadge, QueryState, ExternalLink
client/src/lib/          URL filters, formatting, workspace links, theme colors
scripts/                 grant_system_tables.sh (viewers' system-table access), grant_job_view.sh (app's CAN_VIEW on jobs)
databricks.yml           portable bundle (warehouse + app name are variables)
```
