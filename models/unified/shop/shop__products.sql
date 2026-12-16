with source as (
    select * from {{ ref('src_shop__products') }}
),

renamed as (
    select
        cast(id as bigint)                     as product_id,
        sku,
        name                                   as product_name,
        category                               as product_category,
        {{ cents_to_currency('price_cents') }} as list_price,
        {{ cents_to_currency('cost_cents') }}  as unit_cost,
        cast(is_active as boolean)             as is_active
    from source
)

select * from renamed
