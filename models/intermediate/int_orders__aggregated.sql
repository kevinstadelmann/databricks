-- One row per order with item totals, shipping and what was actually paid.
{% set free_shipping_threshold = 50 %}
{% set shipping_fee = 6.90 %}

with orders as (
    select * from {{ ref('stg_shop__orders') }}
),

items as (
    select
        order_id,
        count(*)             as line_count,
        sum(quantity)        as item_count,
        sum(gross_amount)    as gross_amount,
        sum(discount_amount) as discount_amount,
        sum(net_amount)      as subtotal,
        sum(cost_amount)     as cost_amount,
        sum(gross_margin)    as gross_margin
    from {{ ref('int_order_items__enriched') }}
    group by order_id
),

payments as (
    select
        order_id,
        sum(case when payment_status = 'success' then amount else 0 end) as amount_paid,
        count_if(payment_status = 'failed')                              as failed_payment_count,
        count(distinct case when payment_status = 'success' then payment_method end)
            as payment_method_count,
        -- the "main" method is the one that paid the most
        max_by(payment_method, case when payment_status = 'success' then amount end)
            as primary_payment_method
    from {{ ref('stg_shop__payments') }}
    group by order_id
),

joined as (
    select
        orders.*,
        items.line_count,
        items.item_count,
        items.gross_amount,
        items.discount_amount,
        items.subtotal,
        items.cost_amount,
        items.gross_margin,
        cast(
            case when items.subtotal >= {{ free_shipping_threshold }} then 0 else {{ shipping_fee }} end
            as decimal(18, 2)
        )                                              as shipping_amount,
        coalesce(payments.amount_paid, 0)              as amount_paid,
        coalesce(payments.failed_payment_count, 0)     as failed_payment_count,
        coalesce(payments.payment_method_count, 0) > 1 as is_split_payment,
        payments.primary_payment_method
    from orders
    left join items
        on orders.order_id = items.order_id
    left join payments
        on orders.order_id = payments.order_id
)

select
    order_id,
    customer_id,
    ordered_at,
    order_date,
    order_status,
    sales_channel,
    updated_at,
    line_count,
    item_count,
    gross_amount,
    discount_amount,
    subtotal,
    shipping_amount,
    subtotal + shipping_amount as order_total,
    cost_amount,
    gross_margin,
    amount_paid,
    failed_payment_count,
    is_split_payment,
    primary_payment_method
from joined
