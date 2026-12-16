with source as (
    select * from {{ ref('src_shop__orders') }}
),

renamed as (
    select
        cast(id as bigint)            as order_id,
        cast(customer_id as bigint)   as customer_id,
        cast(order_date as timestamp) as ordered_at,
        cast(order_date as date)      as order_date,
        lower(status)                 as order_status,
        lower(channel)                as sales_channel,
        cast(updated_at as timestamp) as updated_at
    from source
)

select * from renamed
