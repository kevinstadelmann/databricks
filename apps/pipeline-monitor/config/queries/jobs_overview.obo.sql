-- One row per job: last outcome, reliability and duration in the window.
-- The overview's headline numbers are summed from these rows in the browser (one query
-- fewer: each system-table query costs several seconds on a small warehouse).
-- @param window_hours INT = 24
-- @param name_filter STRING
-- @param owner STRING = all
-- @param tag STRING
-- @param run_status STRING = all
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

-- runs matching the run-status filter ('all' = no filter; 'RUNNING' = not finished yet)
matching as (
    select * from classified
    where :run_status = 'all' or coalesce(result_state, 'RUNNING') = :run_status
),

per_job as (
    select
        job_id,
        count(*)                                                                as runs,
        count_if(status = 'succeeded')                                          as succeeded,
        count_if(status = 'failed')                                             as failed,
        count_if(status = 'running')                                            as running,
        percentile_approx(duration_s, 0.5)                                      as median_duration_s,
        max(duration_s)                                                         as max_duration_s
    from matching
    group by job_id
),

-- latest run of each job regardless of the status filter ("is it failing now?")
last_run as (
    select
        job_id,
        max(started_at)                                                         as last_started_at,
        max_by(status, started_at)                                              as last_status,
        max_by(run_id, started_at)                                              as last_run_id,
        max_by(termination_code, started_at)                                    as last_termination_code
    from classified
    group by job_id
)

select
    j.job_id,
    j.job_name,
    j.owner,
    coalesce(j.cron, lower(j.trigger_type), 'manual')                           as schedule,
    j.paused,
    coalesce(p.runs, 0)                                                         as runs,
    coalesce(p.succeeded, 0)                                                    as succeeded,
    coalesce(p.failed, 0)                                                       as failed,
    coalesce(p.running, 0)                                                      as running,
    try_divide(p.succeeded, p.succeeded + p.failed)                             as success_rate,
    coalesce(l.last_status, 'no runs')                                          as last_status,
    l.last_started_at,
    l.last_run_id,
    l.last_termination_code,
    p.median_duration_s,
    p.max_duration_s
from filtered_jobs as j
left join per_job as p on j.job_id = p.job_id
left join last_run as l on j.job_id = l.job_id
-- with a status filter, only jobs that had a matching run
where :run_status = 'all' or p.job_id is not null
order by
    case l.last_status when 'failed' then 0 when 'running' then 1 else 2 end,
    l.last_started_at desc nulls last,
    j.job_name
