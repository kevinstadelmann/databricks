{% snapshot sharedmobility__providers %}

{{
    config(
        schema='sharedmobility',
        unique_key='provider_id',
        strategy='check',
        check_cols=['name', 'vehicle_type', 'timezone', 'url', 'email', 'phone_number', 'purchase_url'],
        hard_deletes='invalidate',
    )
}}

-- SCD2 history of the providers on sharedmobility.ch, from the latest daily
-- reference file in landing. A new version is written when one of check_cols
-- changes; providers that disappear from the feed get dbt_valid_to set.
-- (The feed's own last_updated changes constantly, so it's not a check column.)

with landing as (
    select
        data.providers                                  as records,
        {{ landing_snapshot_at() }}                     as snapshot_at,
        _metadata.file_path                             as source_file
    from {{ landing_files('sharedmobility', 'providers') }}
    where `date` >= current_date() - 7
),

latest as (
    select * from landing
    qualify rank() over (order by snapshot_at desc) = 1
),

providers as (
    select snapshot_at, source_file, explode(records) as provider
    from latest
)

select
    provider.provider_id,
    provider.name,
    provider.vehicle_type,
    provider.timezone,
    provider.url,
    provider.email,
    provider.phone_number,
    provider.purchase_url,
    provider.rental_apps.android.store_uri              as android_app_url,
    provider.rental_apps.ios.store_uri                  as ios_app_url,
    snapshot_at                                         as source_snapshot_at,
    source_file
from providers
qualify row_number() over (partition by provider.provider_id order by provider.name) = 1

{% endsnapshot %}
