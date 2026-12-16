{#
    dev  -> <target.schema>_<custom_schema>   e.g. dbt_kevin_marts
    prod -> <custom_schema>                   e.g. marts
    Models without a custom schema fall back to target.schema.

    "prod" is detected from the dbt target name (local runs: --target prod) or
    from the deploy_target var (Databricks jobs, where the dbt task generates
    its own profile and the target is always called databricks_cluster).
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- set is_prod = target.name == 'prod' or var('deploy_target', '') == 'prod' -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- elif is_prod -%}
        {{ custom_schema_name | trim }}
    {%- else -%}
        {{ target.schema }}_{{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
