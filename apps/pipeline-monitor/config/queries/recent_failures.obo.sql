-- Failed runs in the window, newest first, with the tasks that failed.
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
    j.job_name,
    c.job_id,
    c.run_id,
    c.result_state,
    c.termination_code,
    coalesce(f.failed_tasks, '')                                                as failed_tasks,
    c.duration_s,
    j.owner
from matching as c
inner join filtered_jobs as j on c.job_id = j.job_id
left join failed_tasks as f on c.run_id = f.run_id
where c.status = 'failed'
order by c.started_at desc
limit 100
