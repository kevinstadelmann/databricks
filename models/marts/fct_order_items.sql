with items as (
    select * from {{ ref('int_order_items__enriched') }}
),

orders as (
    select
        order_id,
        customer_id,
        order_date,
        order_status,
        sales_channel
    from {{ ref('stg_shop__orders') }}
)

select
    items.order_item_id,
    items.order_id,
    orders.customer_id,
    orders.order_date,
    orders.order_status,
    orders.sales_channel,
    items.product_id,
    items.sku,
    items.product_name,
    items.product_category,
    items.quantity,
    items.unit_price,
    items.gross_amount,
    items.discount_amount,
    items.net_amount,
    items.cost_amount,
    items.gross_margin
from items
inner join orders
    on items.order_id = orders.order_id
