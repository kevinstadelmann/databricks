{{
    config(
        materialized='incremental',
        incremental_strategy='merge',
        unique_key=['station_id', 'hour_start'],
        liquid_clustered_by=['date_local', 'provider_id'],
    )
}}

-- Station availability per hour. Grain: station_id x hour_start (UTC).
-- Each run recomputes from the last loaded hour on, because that hour may have
-- been incomplete at the previous run (merge on station_id + hour_start).

{%- set loaded_until = max_loaded_value('hour_start') %}

with status as (
    select *
    from {{ ref('sharedmobility__station_status') }}
    {%- if loaded_until %}
    where snapshot_date >= date_sub(date'{{ loaded_until[:10] }}', 1)
      and snapshot_at >= timestamp'{{ loaded_until }}'
    {%- endif %}
)

select
    date_trunc('hour', snapshot_at)                                      as hour_start,
    from_utc_timestamp(date_trunc('hour', snapshot_at), 'Europe/Zurich') as hour_start_local,
    cast(from_utc_timestamp(date_trunc('hour', snapshot_at), 'Europe/Zurich') as date)
        as date_local,
    station_id,
    any_value(provider_id)                                               as provider_id,
    count(*)                                                             as snapshot_count,
    avg(num_vehicles_available)                                          as avg_vehicles_available,
    min(num_vehicles_available)                                          as min_vehicles_available,
    max(num_vehicles_available)                                          as max_vehicles_available,
    avg(case when num_vehicles_available = 0 then 1.0 else 0.0 end)      as share_of_time_empty,
    avg(case when is_renting then 0.0 else 1.0 end)                      as share_of_time_not_renting
from status
group by 1, 2, 3, 4
