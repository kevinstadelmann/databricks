-- Tables one job wrote (output) and read (input) in the window, from Unity Catalog lineage.
-- @param job_id STRING
-- @param window_hours INT = 168
with events as (
    select 'output' as direction, target_table_full_name as table_name, target_type as table_type,
           entity_run_id as run_id, event_time
    from system.access.table_lineage
    where workspace_id = :workspaceId and entity_type = 'JOB' and entity_id = :job_id
      and target_table_full_name is not null
      and event_date >= cast(timestampadd(HOUR, -:window_hours, current_timestamp()) as date)
    union all
    select 'input', source_table_full_name, source_type, entity_run_id, event_time
    from system.access.table_lineage
    where workspace_id = :workspaceId and entity_type = 'JOB' and entity_id = :job_id
      and source_table_full_name is not null
      and event_date >= cast(timestampadd(HOUR, -:window_hours, current_timestamp()) as date)
)

select
    direction,
    table_name,
    lower(any_value(table_type))                                as table_type,
    max(event_time)                                             as last_event_at,
    max_by(run_id, event_time)                                  as last_run_id,
    count(distinct run_id)                                      as runs
from events
group by direction, table_name
order by direction desc, last_event_at desc
