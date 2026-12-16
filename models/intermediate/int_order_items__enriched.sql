-- Order lines joined to the product catalogue, with line-level revenue and margin.
with order_items as (
    select * from {{ ref('stg_shop__order_items') }}
),

products as (
    select * from {{ ref('stg_shop__products') }}
)

select
    order_items.order_item_id,
    order_items.order_id,
    order_items.product_id,
    products.sku,
    products.product_name,
    products.product_category,
    order_items.quantity,
    order_items.unit_price,
    order_items.quantity * order_items.unit_price                               as gross_amount,
    order_items.discount_amount,
    order_items.quantity * order_items.unit_price - order_items.discount_amount as net_amount,
    order_items.quantity * products.unit_cost                                   as cost_amount,
    order_items.quantity * order_items.unit_price
    - order_items.discount_amount
    - order_items.quantity * products.unit_cost                                 as gross_margin
from order_items
left join products
    on order_items.product_id = products.product_id
