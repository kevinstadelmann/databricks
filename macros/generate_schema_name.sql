{#
    dev  -> <target.schema>_<custom_schema>   e.g. dbt_kevin_marts
    prod -> <custom_schema>                   e.g. marts
    Models without a custom schema fall back to target.schema.
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- elif target.name == 'prod' -%}
        {{ custom_schema_name | trim }}
    {%- else -%}
        {{ target.schema }}_{{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
