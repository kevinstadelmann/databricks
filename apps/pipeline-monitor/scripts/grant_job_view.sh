#!/usr/bin/env bash
# Give the app's service principal read-only CAN_VIEW on jobs, so the app can show the error
# messages of failed runs (it reads them via the Jobs API; Databricks Apps can't do that on
# behalf of the viewer). Adds a permission; existing ones are kept.
#
#   scripts/grant_job_view.sh <app-name> <profile> [job-name-substring]
#
# Run it as someone who can manage the jobs. Jobs deployed with bundles that define
# `permissions` get their ACL reset on every deploy: add the grant to the bundle instead
# (service_principal_name: <id printed below>, level: CAN_VIEW).
set -euo pipefail

APP="${1:?usage: $0 <app-name> <profile> [job-name-substring]}"
PROFILE="${2:?usage: $0 <app-name> <profile> [job-name-substring]}"
FILTER="${3:-}"

SP=$(databricks apps get "$APP" --profile "$PROFILE" -o json \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["service_principal_client_id"])')
echo "App service principal: $SP"

databricks jobs list --profile "$PROFILE" -o json \
  | python3 -c 'import json,sys
f=sys.argv[1].lower()
for j in json.load(sys.stdin):
    name=j.get("settings",{}).get("name","")
    if f in name.lower(): print(j["job_id"], name, sep="\t")' "$FILTER" \
  | while IFS=$'\t' read -r job_id name; do
      echo "  CAN_VIEW on $name ($job_id)"
      databricks jobs update-permissions "$job_id" --profile "$PROFILE" --json \
        "{\"access_control_list\":[{\"service_principal_name\":\"$SP\",\"permission_level\":\"CAN_VIEW\"}]}" > /dev/null
    done
