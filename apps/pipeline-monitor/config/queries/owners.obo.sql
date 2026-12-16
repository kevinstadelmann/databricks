-- Job owners in this workspace, for the owner filter.
with latest as (
    select coalesce(run_as_user_name, creator_user_name) as owner, delete_time
    from system.lakeflow.jobs
    where workspace_id = :workspaceId
    qualify row_number() over (partition by job_id order by change_time desc) = 1
)

select distinct owner
from latest
where owner is not null and delete_time is null
order by owner
