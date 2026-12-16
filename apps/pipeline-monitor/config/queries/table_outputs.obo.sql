-- "Output" of the jobs: every table a (filtered) job wrote in the window, from Unity Catalog
-- lineage, with when it was last written and by which run. Jobs that only write files
-- (e.g. to volumes) don't show up here.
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

writes as (
    select
        l.target_table_full_name                                                as table_name,
        l.target_type                                                           as table_type,
        l.entity_id                                                             as job_id,
        l.entity_run_id                                                         as run_id,
        l.event_time
    from system.access.table_lineage as l
    inner join filtered_jobs as j on l.entity_id = j.job_id
    where l.workspace_id = :workspaceId
      and l.entity_type = 'JOB'
      and l.target_table_full_name is not null
      and l.event_date >= cast(timestampadd(HOUR, -:window_hours, current_timestamp()) as date)
      and l.event_time >= timestampadd(HOUR, -:window_hours, current_timestamp())
)

select
    w.table_name,
    lower(any_value(w.table_type))                                              as table_type,
    max(w.event_time)                                                           as last_written_at,
    round(timestampdiff(MINUTE, max(w.event_time), current_timestamp()) / 60.0, 1)
                                                                                as hours_since_write,
    max_by(j.job_name, w.event_time)                                            as written_by_job,
    max_by(w.job_id, w.event_time)                                              as job_id,
    max_by(w.run_id, w.event_time)                                              as last_run_id,
    count(distinct w.run_id)                                                    as runs_writing
from writes as w
inner join filtered_jobs as j on w.job_id = j.job_id
group by w.table_name
order by last_written_at desc
