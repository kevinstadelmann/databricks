with source as (
    select * from {{ ref('src_shop__order_items') }}
),

renamed as (
    select
        cast(id as bigint)                          as order_item_id,
        cast(order_id as bigint)                    as order_id,
        cast(product_id as bigint)                  as product_id,
        cast(quantity as int)                       as quantity,
        {{ cents_to_currency('unit_price_cents') }} as unit_price,
        {{ cents_to_currency('discount_cents') }}   as discount_amount
    from source
)

select * from renamed
