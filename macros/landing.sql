{#
    Helpers for reading crawler files from the landing catalog.

    Crawlers write the raw source responses to the volume
        /Volumes/<landing_catalog>/<source schema>/raw/<feed>/date=YYYY-MM-DD/<feed>_<YYYYMMDDTHHMMSSZ>.json.gz
    where <source schema> follows the same dev/prod naming as dbt schemas.
#}

{% macro landing_volume_path(source) -%}
    /Volumes/{{ var('landing_catalog') }}/{{ generate_schema_name(source, none) | trim }}/raw
{%- endmacro %}


{#- read_files() over one feed. Each file is one JSON document (a whole API response). -#}
{% macro landing_files(source, feed) -%}
    read_files(
        '{{ landing_volume_path(source) }}/{{ feed }}/',
        format => 'json',
        multiLine => true
    )
{%- endmacro %}


{#- Snapshot time of a landing file, parsed from its name (UTC). -#}
{% macro landing_snapshot_at(file_path_column='_metadata.file_path') -%}
    to_timestamp(regexp_extract({{ file_path_column }}, '([0-9]{8}T[0-9]{6}Z)', 1), "yyyyMMdd'T'HHmmssX")
{%- endmacro %}


{#-
    For incremental models: the highest value of `column` already loaded into
    this model, as a string literal usable in SQL, or none on a full build.
    Computed up front (run_query) so the filter on the landing files is a
    constant and Spark can prune the date= partitions instead of reading all files.
-#}
{% macro max_loaded_value(column) -%}
    {%- if execute and is_incremental() -%}
        {%- set result = run_query("select cast(max(" ~ column ~ ") as string) from " ~ this) -%}
        {%- set value = result.columns[0].values()[0] -%}
        {{ return(value if value else none) }}
    {%- endif -%}
    {{ return(none) }}
{%- endmacro %}
