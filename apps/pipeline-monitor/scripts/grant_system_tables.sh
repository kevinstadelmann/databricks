#!/usr/bin/env bash
# Grant the app's service principal read access to the system tables it queries.
# Run once per workspace/app, as a metastore admin (or someone who can grant on `system`).
#
#   scripts/grant_system_tables.sh <app-name> <profile>
#
# The system schemas `lakeflow` and `access` must be enabled for the account (they are by
# default on most workspaces; an account admin can enable them with
# `databricks system-schemas enable <metastore-id> <schema>`).
set -euo pipefail

APP_NAME="${1:?usage: $0 <app-name> <profile>}"
PROFILE="${2:?usage: $0 <app-name> <profile>}"

SP=$(databricks apps get "$APP_NAME" --profile "$PROFILE" -o json \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["service_principal_client_id"])')
echo "Granting system-table access to service principal $SP (app $APP_NAME)"

run() {
  echo "  $1"
  databricks experimental aitools tools query "$1" --profile "$PROFILE" > /dev/null
}

run "GRANT USE CATALOG ON CATALOG system TO \`$SP\`"
for schema in lakeflow access; do
  run "GRANT USE SCHEMA ON SCHEMA system.$schema TO \`$SP\`"
done
for table in lakeflow.jobs lakeflow.job_run_timeline lakeflow.job_task_run_timeline access.table_lineage; do
  run "GRANT SELECT ON TABLE system.$table TO \`$SP\`"
done
echo "Done. Reload the app."
