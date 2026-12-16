{{
    config(
        materialized='incremental',
        incremental_strategy='append',
        on_schema_change='append_new_columns',
        liquid_clustered_by=['snapshot_date', 'provider_id'],
    )
}}

-- One row per station per snapshot (every 15 min): availability history of all
-- docking stations / pick-up points. Append-only; each landing file is loaded once.

{%- set loaded_until = max_loaded_value('snapshot_at') %}

with landing as (
    select
        data.stations                   as records,
        timestamp_seconds(last_updated) as feed_last_updated_at,
        {{ landing_snapshot_at() }}     as snapshot_at,
        _metadata.file_path             as source_file
    from {{ landing_files('sharedmobility', 'station_status') }}
    {%- if loaded_until %}
    where `date` >= date_sub(date'{{ loaded_until[:10] }}', 1)
    {%- endif %}
),

new_files as (
    select * from landing
    {%- if loaded_until %}
        where snapshot_at > timestamp '{{ loaded_until }}'
    {%- endif %}
),

stations as (
    select
        snapshot_at,
        feed_last_updated_at,
        source_file,
        explode(records) as station
    from new_files
),

deduplicated as (
    select *
    from stations
    qualify row_number() over (
        partition by snapshot_at, station.station_id order by station.last_reported desc
    ) = 1
)

select
    snapshot_at,
    cast(snapshot_at as date)                as snapshot_date,
    station.station_id,
    station.provider_id,
    cast(station.num_bikes_available as int) as num_vehicles_available,
    -- some providers report 999999 for "unlimited" docks
    case
        when station.num_docks_available >= 99999 then null
        else cast(station.num_docks_available as int)
    end                                      as num_docks_available,
    station.is_installed,
    station.is_renting,
    station.is_returning,
    timestamp_seconds(station.last_reported) as last_reported_at,
    feed_last_updated_at,
    source_file,
    current_timestamp()                      as _loaded_at
from deduplicated
