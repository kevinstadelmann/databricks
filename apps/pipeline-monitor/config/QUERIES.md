# Queries

All queries read Databricks **system tables** only, so the app works in any workspace:

- `system.lakeflow.jobs`, `job_run_timeline`, `job_task_run_timeline`: job definitions and runs
- `system.access.table_lineage`: which tables each job run read and wrote ("output")

Files are named `<key>.obo.sql`: they run **as the viewing user** (on-behalf-of), so the app
needs no system-table access itself. The query key is the name without `.obo.sql`.

Every query is scoped to the workspace the app runs in via `:workspaceId`, which the AppKit
analytics plugin injects on the server (it must not be annotated with `-- @param`).

Shared filter parameters (empty string = no filter):

| Param          | Meaning                                                                                                                                                                                                                                                  |
| -------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `window_hours` | Look-back window for runs and lineage                                                                                                                                                                                                                    |
| `name_filter`  | Case-insensitive substring of the job name                                                                                                                                                                                                               |
| `owner`        | Run-as user or creator of the job (`all` = everyone)                                                                                                                                                                                                     |
| `tag`          | Job tag: `key` (tag present) or `key=value`                                                                                                                                                                                                              |
| `run_status`   | Run result state: `SUCCEEDED`, `FAILED`, `ERROR`, `TIMED_OUT`, `CANCELLED`, `SKIPPED`, `BLOCKED`, or `RUNNING` (unfinished); `all` = no filter. Narrows run counts, chart and failures; a job's last-run status ignores it. Not used by `table_outputs`. |

The job filter block is repeated in each file on purpose: each query file is self-contained.
