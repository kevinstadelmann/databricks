-- Run history of one job (newest first).
-- @param job_id STRING
-- @param window_hours INT = 168
with runs as (
    select
        run_id,
        min(period_start_time)                                  as started_at,
        max(period_end_time)                                    as ended_at,
        max_by(result_state, period_end_time)                   as result_state,
        max_by(termination_code, period_end_time)               as termination_code,
        any_value(trigger_type)                                 as trigger_type,
        sum(queue_duration_seconds)                             as queue_s,
        sum(setup_duration_seconds)                             as setup_s,
        sum(execution_duration_seconds)                         as execution_s
    from system.lakeflow.job_run_timeline
    where workspace_id = :workspaceId
      and job_id = :job_id
      and period_start_time >= timestampadd(HOUR, -:window_hours, current_timestamp())
    group by run_id
)

select
    run_id,
    started_at,
    ended_at,
    coalesce(result_state, 'RUNNING')                           as result_state,
    termination_code,
    lower(trigger_type)                                         as trigger_type,
    timestampdiff(SECOND, started_at, ended_at)                 as duration_s,
    queue_s,
    setup_s,
    execution_s
from runs
order by started_at desc
limit 500
