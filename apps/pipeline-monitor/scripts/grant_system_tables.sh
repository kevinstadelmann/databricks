#!/usr/bin/env bash
# Let a user group read the system tables the app queries. The app runs every query as the
# viewing user, so whoever should use the app needs these grants (directly or via a group).
# Run as a metastore admin:
#
#   scripts/grant_system_tables.sh <group-or-user> <profile>
#   scripts/grant_system_tables.sh data-engineers my-workspace
#
# Not possible on Databricks Free Edition, where only account admins (which includes the
# workspace owner) can read system tables. Those users can use the app without any grants.
set -euo pipefail

PRINCIPAL="${1:?usage: $0 <group-or-user> <profile>}"
PROFILE="${2:?usage: $0 <group-or-user> <profile>}"

run() {
  echo "  $1"
  databricks experimental aitools tools query "$1" --profile "$PROFILE" > /dev/null
}

echo "Granting system-table read access to $PRINCIPAL"
run "GRANT USE CATALOG ON CATALOG system TO \`$PRINCIPAL\`"
for schema in lakeflow access; do
  run "GRANT USE SCHEMA ON SCHEMA system.$schema TO \`$PRINCIPAL\`"
done
for table in lakeflow.jobs lakeflow.job_run_timeline lakeflow.job_task_run_timeline access.table_lineage; do
  run "GRANT SELECT ON TABLE system.$table TO \`$PRINCIPAL\`"
done
echo "Done."
