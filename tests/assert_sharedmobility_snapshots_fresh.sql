-- Warns when the newest vehicle snapshot in unified is older than 2 hours:
-- the crawler is probably failing, and the source has no history to backfill from.
{{ config(severity='warn') }}

select max(snapshot_at) as latest_snapshot_at
from {{ ref('sharedmobility__vehicle_status') }}
where snapshot_date >= current_date() - 2
having
    max(snapshot_at) is null
    or max(snapshot_at) < current_timestamp() - interval 2 hours
