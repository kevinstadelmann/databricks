{{
    config(
        materialized='incremental',
        incremental_strategy='merge',
        unique_key='order_id',
        on_schema_change='append_new_columns',
        liquid_clustered_by=['order_date'],
    )
}}

-- Incremental: on each run only orders updated since the last load are merged.
-- Full rebuild: dbt run --select fct_orders --full-refresh

with orders as (
    select * from {{ ref('int_orders__aggregated') }} as new_rows

    {% if is_incremental() %}
        -- small lookback window catches late-arriving updates
        where new_rows.updated_at > (  -- noqa: RF03
            select coalesce(max(loaded.updated_at), timestamp '1900-01-01') - interval 3 days
            from {{ this }} as loaded
        )
    {% endif %}
)

select
    order_id,
    customer_id,
    ordered_at,
    order_date,
    order_status,
    sales_channel,
    line_count,
    item_count,
    gross_amount,
    discount_amount,
    subtotal,
    shipping_amount,
    order_total,
    cost_amount,
    gross_margin,
    amount_paid,
    failed_payment_count,
    is_split_payment,
    primary_payment_method,
    order_status in ('shipped', 'completed') as is_revenue_order,
    updated_at,
    current_timestamp()                      as _loaded_at
from orders
