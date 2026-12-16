with source as (
    select * from {{ ref('src_shop__customers') }}
),

renamed as (
    select
        cast(id as bigint)                as customer_id,
        trim(first_name)                  as first_name,
        trim(last_name)                   as last_name,
        nullif(lower(trim(email)), '')    as email,
        city,
        upper(country_code)               as country_code,
        cast(created_at as timestamp)     as signed_up_at,
        cast(marketing_opt_in as boolean) as is_marketing_opt_in
    from source
)

select * from renamed
