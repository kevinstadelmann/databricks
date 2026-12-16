-- Headline numbers for the selected window and filters.
-- @param window_hours INT = 24
-- @param name_filter STRING
-- @param owner STRING = all
-- @param tag STRING
with
-- latest definition of every job in this workspace, filtered by team filters
jobs as (
    select
        job_id,
        coalesce(name, concat('job ', job_id))                  as job_name,
        coalesce(run_as_user_name, creator_user_name)           as owner,
        tags,
        paused,
        trigger.schedule.quartz_cron_expression                 as cron,
        trigger_type,
        deployment.kind                                         as deployment_kind,
        delete_time
    from system.lakeflow.jobs
    where workspace_id = :workspaceId
    qualify row_number() over (partition by job_id order by change_time desc) = 1
),

filtered_jobs as (
    select * from jobs
    where delete_time is null
      and (:name_filter = '' or lower(job_name) like concat('%', lower(:name_filter), '%'))
      and (:owner = 'all' or owner = :owner)
      and (
          :tag = ''
          or (instr(:tag, '=') > 0 and tags[split_part(:tag, '=', 1)] = split_part(:tag, '=', 2))
          or (instr(:tag, '=') = 0 and array_contains(map_keys(tags), :tag))
      )
),

-- one row per job run (the timeline splits long runs into hourly slices)
runs as (
    select
        t.job_id,
        t.run_id,
        min(t.period_start_time)                                as started_at,
        max(t.period_end_time)                                  as ended_at,
        max_by(t.result_state, t.period_end_time)               as result_state,
        max_by(t.termination_code, t.period_end_time)           as termination_code,
        any_value(t.trigger_type)                               as trigger_type
    from system.lakeflow.job_run_timeline as t
    inner join filtered_jobs as j on t.job_id = j.job_id
    where t.workspace_id = :workspaceId
      and t.period_start_time >= timestampadd(HOUR, -:window_hours, current_timestamp())
    group by t.job_id, t.run_id
),

classified as (
    select
        *,
        case
            when result_state is null then 'running'
            when result_state in ('SUCCEEDED', 'SUCCEEDED_WITH_FAILURES') then 'succeeded'
            when result_state in ('FAILED', 'ERROR', 'TIMED_OUT') then 'failed'
            else 'other'
        end                                                     as status,
        timestampdiff(SECOND, started_at, ended_at)             as duration_s
    from runs
),

last_runs as (
    select job_id, status
    from classified
    where status <> 'running'
    qualify row_number() over (partition by job_id order by started_at desc) = 1
)

select
    (select count(*) from filtered_jobs)                                        as jobs,
    count(*)                                                                    as runs,
    count_if(status = 'succeeded')                                              as succeeded,
    count_if(status = 'failed')                                                 as failed,
    count_if(status = 'running')                                                as running,
    try_divide(count_if(status = 'succeeded'), count_if(status in ('succeeded', 'failed')))
                                                                                as success_rate,
    (select count(*) from last_runs where status = 'failed')                    as jobs_failing_now,
    (select max(period_end_time) from system.lakeflow.job_run_timeline
     where workspace_id = :workspaceId and period_start_time >= current_timestamp() - interval 2 days)
                                                                                as system_data_until
from classified
