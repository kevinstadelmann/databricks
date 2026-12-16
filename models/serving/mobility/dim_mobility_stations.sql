-- Current stations / pick-up points with provider and map attributes.
with history as (
    select * from {{ ref('sharedmobility__stations') }}
),

first_seen as (
    select
        station_id,
        min(dbt_valid_from) as first_seen_at
    from history
    group by station_id
),

current_stations as (
    select * from history
    where dbt_valid_to is null
)

select
    s.station_id,
    s.provider_id,
    p.provider_name,
    p.vehicle_type,
    s.name                                as station_name,
    s.short_name,
    s.address,
    s.post_code,
    s.lat,
    s.lon,
    h3_longlatash3string(s.lon, s.lat, 8) as h3_cell_r8,
    s.capacity,
    f.first_seen_at,
    s.dbt_valid_from                      as current_version_since
from current_stations as s
left join first_seen as f
    on s.station_id = f.station_id
left join {{ ref('dim_mobility_providers') }} as p
    on s.provider_id = p.provider_id
