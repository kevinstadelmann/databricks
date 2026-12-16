-- Current version of every shared mobility provider (from the SCD2 snapshot).
select
    provider_id,
    name               as provider_name,
    vehicle_type,
    url,
    android_app_url,
    ios_app_url,
    dbt_valid_from     as valid_from,
    source_snapshot_at as last_seen_in_feed_at
from {{ ref('sharedmobility__providers') }}
where dbt_valid_to is null
