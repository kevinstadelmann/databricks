-- Shipped, completed and returned orders must have been paid in full.
-- Returns the orders where payments and the computed order total disagree.
select
    order_id,
    order_status,
    order_total,
    amount_paid
from {{ ref('fct_orders') }}
where
    order_status in ('shipped', 'completed', 'returned')
    and abs(order_total - amount_paid) > 0.01
