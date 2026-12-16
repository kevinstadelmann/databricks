with customers as (
    select * from {{ ref('stg_shop__customers') }}
),

orders as (
    select * from {{ ref('int_orders__aggregated') }}
),

customer_orders as (
    select
        customer_id,
        min(ordered_at)                                    as first_ordered_at,
        max(ordered_at)                                    as last_ordered_at,
        count(*)                                           as order_count,
        count_if(order_status in ('shipped', 'completed')) as revenue_order_count,
        count_if(order_status = 'returned')                as returned_order_count,
        sum(case when order_status in ('shipped', 'completed') then order_total else 0 end)
            as lifetime_value,
        sum(case when order_status in ('shipped', 'completed') then gross_margin else 0 end)
            as lifetime_gross_margin
    from orders
    group by customer_id
)

select
    customers.customer_id,
    customers.first_name,
    customers.last_name,
    customers.email,
    customers.city,
    customers.country_code,
    customers.signed_up_at,
    customers.is_marketing_opt_in,
    customer_orders.first_ordered_at,
    customer_orders.last_ordered_at,
    coalesce(customer_orders.order_count, 0)           as order_count,
    coalesce(customer_orders.revenue_order_count, 0)   as revenue_order_count,
    coalesce(customer_orders.returned_order_count, 0)  as returned_order_count,
    coalesce(customer_orders.lifetime_value, 0)        as lifetime_value,
    coalesce(customer_orders.lifetime_gross_margin, 0) as lifetime_gross_margin,
    case
        when customer_orders.customer_id is null then 'never_ordered'
        when customer_orders.revenue_order_count >= 15 then 'vip'
        when customer_orders.revenue_order_count >= 5 then 'regular'
        else 'occasional'
    end                                                as customer_segment
from customers
left join customer_orders
    on customers.customer_id = customer_orders.customer_id
