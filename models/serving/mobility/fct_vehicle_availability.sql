{{
    config(
        materialized='incremental',
        incremental_strategy='append',
        liquid_clustered_by=['snapshot_date_local', 'provider_id'],
    )
}}

-- Free-floating vehicles per snapshot, provider and H3 cell (resolution 8, about 0.7 km²).
-- Grain: snapshot_at x provider_id x h3_cell_r8. Use it for maps and time series
-- ("how many e-scooters are available around Zurich HB at 8:00 on weekdays?").

{%- set loaded_until = max_loaded_value('snapshot_at') %}

with vehicles as (
    select *
    from {{ ref('sharedmobility__vehicle_status') }}
    {%- if loaded_until %}
    where snapshot_date >= date_sub(date'{{ loaded_until[:10] }}', 1)
      and snapshot_at > timestamp'{{ loaded_until }}'
    {%- endif %}
),

aggregated as (
    select
        snapshot_at,
        provider_id,
        h3_longlatash3string(lon, lat, 8)             as h3_cell_r8,
        avg(lat)                                      as lat,
        avg(lon)                                      as lon,
        count(*)                                      as vehicles_total,
        count_if(not is_reserved and not is_disabled) as vehicles_available,
        count_if(is_reserved)                         as vehicles_reserved,
        count_if(is_disabled)                         as vehicles_disabled
    from vehicles
    group by all
)

select
    a.snapshot_at,
    from_utc_timestamp(a.snapshot_at, 'Europe/Zurich')               as snapshot_at_local,
    cast(from_utc_timestamp(a.snapshot_at, 'Europe/Zurich') as date) as snapshot_date_local,
    hour(from_utc_timestamp(a.snapshot_at, 'Europe/Zurich'))         as snapshot_hour_local,
    a.provider_id,
    p.provider_name,
    p.vehicle_type,
    a.h3_cell_r8,
    a.lat,
    a.lon,
    a.vehicles_total,
    a.vehicles_available,
    a.vehicles_reserved,
    a.vehicles_disabled
from aggregated as a
left join {{ ref('dim_mobility_providers') }} as p
    on a.provider_id = p.provider_id
