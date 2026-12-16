with products as (
    select * from {{ ref('stg_shop__products') }}
),

sales as (
    select
        product_id,
        sum(quantity)     as units_sold,
        sum(net_amount)   as net_revenue,
        sum(gross_margin) as gross_margin
    from {{ ref('fct_order_items') }}
    where order_status in ('shipped', 'completed')
    group by product_id
)

select
    products.product_id,
    products.sku,
    products.product_name,
    products.product_category,
    products.list_price,
    products.unit_cost,
    products.list_price - products.unit_cost as unit_margin,
    products.is_active,
    coalesce(sales.units_sold, 0)            as units_sold,
    coalesce(sales.net_revenue, 0)           as net_revenue,
    coalesce(sales.gross_margin, 0)          as gross_margin
from products
left join sales
    on products.product_id = sales.product_id
