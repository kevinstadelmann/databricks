-- Definition of one job (latest version).
-- @param job_id STRING
select
    job_id,
    coalesce(name, concat('job ', job_id))                      as job_name,
    description,
    coalesce(run_as_user_name, creator_user_name)               as owner,
    creator_user_name,
    trigger.schedule.quartz_cron_expression                     as cron,
    trigger.schedule.timezone_id                                as timezone,
    lower(trigger_type)                                         as trigger_type,
    paused,
    timeout_seconds,
    deployment.kind                                             as deployment_kind,
    to_json(tags)                                               as tags,
    create_time,
    change_time,
    delete_time
from system.lakeflow.jobs
where workspace_id = :workspaceId
  and job_id = :job_id
qualify row_number() over (partition by job_id order by change_time desc) = 1
