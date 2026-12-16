with source as (
    select * from {{ ref('src_shop__payments') }}
),

renamed as (
    select
        cast(id as bigint)                      as payment_id,
        cast(order_id as bigint)                as order_id,
        lower(payment_method)                   as payment_method,
        {{ cents_to_currency('amount_cents') }} as amount,
        lower(status)                           as payment_status
    from source
)

select * from renamed
