#!/usr/bin/env bash
# Copy the AppKit app's queries into this app (the two apps share the same SQL).
set -euo pipefail
cd "$(dirname "$0")/.."
rm -f queries/*.sql
for f in ../pipeline-monitor/config/queries/*.obo.sql; do cp "$f" "queries/$(basename "$f" .obo.sql).sql"; done
ls queries
