{#
    Node names must be unique across the project, table names only per schema.
    So nodes are named <schema>__<table> (or src_<schema>__<table> for seeds) and
    the prefix is dropped for the table name:

        seed     src_shop__customers           -> landing.shop.customers
        model    shop__customers               -> unified.shop.customers
        snapshot sharedmobility__stations      -> unified.sharedmobility.stations

    Only a prefix that matches the node's own schema is dropped, so e.g.
    int_orders__aggregated or fct_orders keep their names.
#}
{% macro generate_alias_name(custom_alias_name=none, node=none) -%}
    {%- set schema = node.config.schema -%}
    {%- set parts = node.name.split('__', 1) -%}
    {%- if custom_alias_name -%}
        {{ custom_alias_name | trim }}
    {%- elif schema and parts | length == 2 and parts[0] in [schema, 'src_' ~ schema] -%}
        {{ parts[1] }}
    {%- elif node.version -%}
        {{ return(node.name ~ "_v" ~ (node.version | replace(".", "_"))) }}
    {%- else -%}
        {{ node.name }}
    {%- endif -%}
{%- endmacro %}
