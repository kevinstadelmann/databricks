-- Daily revenue by sales channel, for dashboards.
select
    order_date,
    sales_channel,
    count(*)                                                             as order_count,
    count_if(is_revenue_order)                                           as revenue_order_count,
    sum(case when is_revenue_order then order_total else 0 end)          as revenue,
    sum(case when is_revenue_order then gross_margin else 0 end)         as gross_margin,
    sum(case when order_status = 'returned' then order_total else 0 end) as returned_amount
from {{ ref('fct_orders') }}
group by order_date, sales_channel
