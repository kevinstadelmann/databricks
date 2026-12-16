{% snapshot sharedmobility__stations %}

{{
    config(
        schema='sharedmobility',
        unique_key='station_id',
        strategy='check',
        check_cols=['provider_id', 'name', 'short_name', 'lat', 'lon', 'address', 'post_code',
                    'region_id', 'capacity'],
        hard_deletes='invalidate',
    )
}}

-- SCD2 history of all stations / pick-up points (name, location, capacity, ...),
-- from the latest daily reference file in landing. Stations removed from the feed
-- get dbt_valid_to set, so you can see when a station opened, moved or closed.

with landing as (
    select
        data.stations                                   as records,
        {{ landing_snapshot_at() }}                     as snapshot_at,
        _metadata.file_path                             as source_file
    from {{ landing_files('sharedmobility', 'station_information') }}
    where `date` >= current_date() - 7
),

latest as (
    select * from landing
    qualify rank() over (order by snapshot_at desc) = 1
),

stations as (
    select snapshot_at, source_file, explode(records) as station
    from latest
)

select
    station.station_id,
    station.provider_id,
    station.name,
    station.short_name,
    cast(station.lat as double)                         as lat,
    cast(station.lon as double)                         as lon,
    station.address,
    station.post_code,
    station.region_id,
    cast(station.capacity as int)                       as capacity,
    snapshot_at                                         as source_snapshot_at,
    source_file
from stations
qualify row_number() over (partition by station.station_id order by station.name) = 1

{% endsnapshot %}
