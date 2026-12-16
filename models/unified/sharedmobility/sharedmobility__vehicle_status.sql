{{
    config(
        materialized='incremental',
        incremental_strategy='append',
        on_schema_change='append_new_columns',
        liquid_clustered_by=['snapshot_date', 'provider_id'],
    )
}}

-- One row per vehicle per snapshot (every 15 min): the full history of free-floating
-- shared vehicles in Switzerland. Append-only; each landing file is loaded exactly once.
-- Note: GBFS rotates vehicle_id after every trip, so ids can't be followed across trips.

{%- set loaded_until = max_loaded_value('snapshot_at') %}

with landing as (
    select
        data.bikes                      as records,
        timestamp_seconds(last_updated) as feed_last_updated_at,
        {{ landing_snapshot_at() }}     as snapshot_at,
        _metadata.file_path             as source_file
    from {{ landing_files('sharedmobility', 'free_bike_status') }}
    {%- if loaded_until %}
    -- prune date= folders first, then keep only files newer than what's loaded
    where `date` >= date_sub(date'{{ loaded_until[:10] }}', 1)
    {%- endif %}
),

new_files as (
    select * from landing
    {%- if loaded_until %}
        where snapshot_at > timestamp '{{ loaded_until }}'
    {%- endif %}
),

vehicles as (
    select
        snapshot_at,
        feed_last_updated_at,
        source_file,
        explode(records) as vehicle
    from new_files
),

deduplicated as (
    -- the feed occasionally lists the same vehicle twice in one snapshot
    select *
    from vehicles
    qualify row_number() over (partition by snapshot_at, vehicle.bike_id order by vehicle.lat, vehicle.lon) = 1
)

select
    snapshot_at,
    cast(snapshot_at as date)   as snapshot_date,
    vehicle.bike_id             as vehicle_id,
    vehicle.provider_id,
    vehicle.vehicle_type_id,
    cast(vehicle.lat as double) as lat,
    cast(vehicle.lon as double) as lon,
    vehicle.is_reserved,
    vehicle.is_disabled,
    feed_last_updated_at,
    source_file,
    current_timestamp()         as _loaded_at
from deduplicated
