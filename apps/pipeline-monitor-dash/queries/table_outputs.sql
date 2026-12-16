-- "Output" of the jobs: every table a (filtered) job wrote in the window, from Unity Catalog
-- lineage, with when it was last written and by which run. Jobs that only write files
-- (e.g. to volumes) don't show up here.
-- Jobs that wrote tables but aren't in system.lakeflow.jobs yet (it lags hours behind the run timeline,
-- which lags minutes) are kept: named "job <id>" with in_jobs_table = false; the app fills in
-- name and owner from the Jobs API. Each system table is referenced once (CTEs used twice are
-- planned twice, and planning a system-table reference takes seconds).
-- @param window_hours INT = 24
-- @param name_filter STRING
-- @param owner STRING = all
-- @param tag STRING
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

all_writes as (
    select
        l.target_table_full_name                                                as table_name,
        l.target_type                                                           as table_type,
        l.entity_id                                                             as job_id,
        l.entity_run_id                                                         as run_id,
        l.event_time
    from system.access.table_lineage as l
    where l.workspace_id = :workspaceId
      and l.entity_type = 'JOB'
      and l.target_table_full_name is not null
      and l.event_date >= cast(timestampadd(HOUR, -:window_hours, current_timestamp()) as date)
      and l.event_time >= timestampadd(HOUR, -:window_hours, current_timestamp())
),

-- writes of the jobs that match the team filters
writes as (
    select
        w.*,
        coalesce(k.job_name, concat('job ', w.job_id))          as job_name,
        k.job_id is not null                                    as in_jobs_table
    from all_writes as w
    left join known_jobs as k on w.job_id = k.job_id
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
)

select
    table_name,
    lower(any_value(table_type))                                                as table_type,
    max(event_time)                                                             as last_written_at,
    round(timestampdiff(MINUTE, max(event_time), current_timestamp()) / 60.0, 1)
                                                                                as hours_since_write,
    max_by(job_name, event_time)                                                as written_by_job,
    max_by(in_jobs_table, event_time)                                           as job_in_jobs_table,
    max_by(job_id, event_time)                                                  as job_id,
    max_by(run_id, event_time)                                                  as last_run_id,
    count(distinct run_id)                                                      as runs_writing
from writes
group by table_name
order by last_written_at desc
