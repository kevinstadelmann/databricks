-- One row per job: last outcome, reliability and duration in the window.
-- The overview's headline numbers are summed from these rows by the app (one query fewer).
-- Jobs that ran but aren't in system.lakeflow.jobs yet (it lags hours behind the run timeline,
-- which lags minutes) are kept: named "job <id>" with in_jobs_table = false; the app fills in
-- name and owner from the Jobs API. Each system table is referenced once (CTEs used twice are
-- planned twice, and planning a system-table reference takes seconds).
-- @param window_hours INT = 24
-- @param name_filter STRING
-- @param owner STRING = all
-- @param tag STRING
-- @param run_status STRING = all
with
-- latest definition of every job in this workspace
known_jobs as (
    select
        job_id,
        coalesce(name, concat('job ', job_id))                  as job_name,
        coalesce(run_as_user_name, creator_user_name)           as owner,
        tags,
        paused,
        trigger.schedule.quartz_cron_expression                 as cron,
        trigger_type,
        delete_time
    from system.lakeflow.jobs
    where workspace_id = :workspaceId
    qualify row_number() over (partition by job_id order by change_time desc) = 1
),

-- one row per job run in the window (the timeline splits long runs into hourly slices)
all_runs as (
    select
        t.job_id,
        t.run_id,
        min(t.period_start_time)                                as started_at,
        max(t.period_end_time)                                  as ended_at,
        max_by(t.result_state, t.period_end_time)               as result_state,
        max_by(t.termination_code, t.period_end_time)           as termination_code
    from system.lakeflow.job_run_timeline as t
    where t.workspace_id = :workspaceId
      and t.period_start_time >= timestampadd(HOUR, -:window_hours, current_timestamp())
    group by t.job_id, t.run_id
),

-- every job with its runs in the window: jobs without runs too, and runs of jobs that
-- aren't in system.lakeflow.jobs yet
job_runs as (
    select
        coalesce(k.job_id, r.job_id)                            as job_id,
        coalesce(k.job_name, concat('job ', r.job_id))          as job_name,
        k.owner,
        k.paused,
        k.cron,
        k.trigger_type,
        k.job_id is not null                                    as in_jobs_table,
        r.run_id,
        r.started_at,
        r.ended_at,
        r.result_state,
        r.termination_code
    from known_jobs as k
    full outer join all_runs as r on k.job_id = r.job_id
    where case
        -- not in system.lakeflow.jobs yet: nothing to match a filter against
        when k.job_id is null then :name_filter = '' and :owner = 'all' and :tag = ''
        else k.delete_time is null
            and (:name_filter = '' or lower(k.job_name) like concat('%', lower(:name_filter), '%'))
            and (:owner = 'all' or k.owner = :owner)
            and (
                :tag = ''
                or (instr(:tag, '=') > 0 and k.tags[split_part(:tag, '=', 1)] = split_part(:tag, '=', 2))
                or (instr(:tag, '=') = 0 and array_contains(map_keys(k.tags), :tag))
            )
    end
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
        timestampdiff(SECOND, started_at, ended_at)             as duration_s,
        -- counts toward the per-job numbers: a run that matches the run-status filter
        run_id is not null
            and (:run_status = 'all' or coalesce(result_state, 'RUNNING') = :run_status) as is_match
    from job_runs
)

-- one pass: per-job numbers over matching runs, "last run" over all runs (is it failing now?)
select
    job_id,
    any_value(job_name)                                                         as job_name,
    any_value(owner)                                                            as owner,
    -- unknown until system.lakeflow.jobs has the job
    case when any_value(in_jobs_table)
        then coalesce(any_value(cron), lower(any_value(trigger_type)), 'manual') end as schedule,
    any_value(paused)                                                           as paused,
    any_value(in_jobs_table)                                                    as in_jobs_table,
    count_if(is_match)                                                          as runs,
    count_if(is_match and status = 'succeeded')                                 as succeeded,
    count_if(is_match and status = 'failed')                                    as failed,
    count_if(is_match and status = 'running')                                   as running,
    try_divide(
        count_if(is_match and status = 'succeeded'),
        count_if(is_match and status in ('succeeded', 'failed'))
    )                                                                           as success_rate,
    coalesce(max_by(status, started_at), 'no runs')                             as last_status,
    max(started_at)                                                             as last_started_at,
    max_by(run_id, started_at)                                                  as last_run_id,
    max_by(termination_code, started_at)                                        as last_termination_code,
    percentile_approx(case when is_match then duration_s end, 0.5)              as median_duration_s,
    max(case when is_match then duration_s end)                                 as max_duration_s
from classified
group by job_id
-- with a status filter, only jobs that had a matching run
having :run_status = 'all' or count_if(is_match) > 0
order by
    case last_status when 'failed' then 0 when 'running' then 1 else 2 end,
    last_started_at desc nulls last,
    job_name
