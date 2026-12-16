{#
    dev  -> <target.schema>_<custom_schema>   e.g. dev_kevin_sharedmobility
    prod -> <custom_schema>                   e.g. sharedmobility
    Nodes without a custom schema fall back to target.schema.

    The dev prefix (target.schema = dev_<you>) deliberately matches the prefix the
    bundle gives its own schemas in development mode, so dbt finds the dev landing
    volume at landing.dev_<you>_<source>.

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
