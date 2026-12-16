-- Failed runs in the window, newest first, with the tasks that failed.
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

-- runs of the jobs that match the team filters
runs as (
    select
        r.*,
        coalesce(k.job_name, concat('job ', r.job_id))          as job_name,
        k.owner,
        k.job_id is not null                                    as in_jobs_table
    from all_runs as r
    left join known_jobs as k on r.job_id = k.job_id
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
        timestampdiff(SECOND, started_at, ended_at)             as duration_s
    from runs
),

-- runs matching the run-status filter ('all' = no filter; 'RUNNING' = not finished yet)
matching as (
    select * from classified
    where :run_status = 'all' or coalesce(result_state, 'RUNNING') = :run_status
),

failed_tasks as (
    select
        job_run_id                                                              as run_id,
        concat_ws(', ', collect_set(task_key))                                  as failed_tasks
    from system.lakeflow.job_task_run_timeline
    where workspace_id = :workspaceId
      and period_start_time >= timestampadd(HOUR, -:window_hours - 24, current_timestamp())
      and result_state in ('FAILED', 'ERROR', 'TIMED_OUT')
    group by job_run_id
)

select
    c.started_at,
    c.job_name,
    c.job_id,
    c.run_id,
    c.result_state,
    c.termination_code,
    coalesce(f.failed_tasks, '')                                                as failed_tasks,
    c.duration_s,
    c.owner,
    c.in_jobs_table
from matching as c
left join failed_tasks as f on c.run_id = f.run_id
where c.status = 'failed'
order by c.started_at desc
limit 100
