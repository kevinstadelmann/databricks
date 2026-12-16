#!/usr/bin/env bash
# One-time setup: create the three Unity Catalog catalogs of the platform.
# Bundles can't manage catalogs, so this runs once per workspace (idempotent).
#
#   landing  raw data exactly as the source system delivers it (files, seeds)
#   unified  cleaned, typed, deduplicated history, kept forever (incl. dbt snapshots)
#   serving  modelled data for dashboards and applications
#
# Uses SQL (CREATE CATALOG) rather than `databricks catalogs create`, because on
# workspaces with Default Storage (e.g. Free Edition) only SQL/UI can create
# catalogs without an explicit storage location. Runs on the default SQL warehouse.
#
# Usage: scripts/bootstrap_catalogs.sh [--profile <profile>]
set -euo pipefail

declare -A COMMENTS=(
  [landing]="Raw data as delivered by the source systems (crawler files, seeds)."
  [unified]="Cleaned, typed and historised data. Persisted for all eternity."
  [serving]="Modelled data for dashboards and applications."
)

for catalog in landing unified serving; do
  databricks experimental aitools tools query \
    "CREATE CATALOG IF NOT EXISTS ${catalog} COMMENT '${COMMENTS[$catalog]}'" "$@" >/dev/null
  echo "catalog ${catalog}: ok"
done
