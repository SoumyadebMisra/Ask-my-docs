begin;

alter table public.workspace_blobs
    add column version integer check (version > 0),
    add column published_at timestamptz,
    add column size_bytes integer not null default 2228224
        check (size_bytes between 1 and 2228224);

-- The current ZIP is the only revision guaranteed to still exist before this migration.
update public.workspace_blobs b
set version = p.revision, retire_at = p.expires_at,
    published_at = coalesce(
        (select o.created_at from storage.objects o
         where o.bucket_id = 'ask-docs-projects' and o.name = b.object_path),
        p.created_at
    ),
    size_bytes = coalesce(
        (select (o.metadata->>'size')::integer from storage.objects o
         where o.bucket_id = 'ask-docs-projects' and o.name = b.object_path),
        b.size_bytes
    )
from public.workspace_projects p
where p.id = b.project_id and p.object_path = b.object_path and p.revision > 0;

create unique index workspace_blobs_version_idx
    on public.workspace_blobs (project_id, version) where version is not null;

-- The default keeps older app builds compatible, with a conservative reservation.
drop function public.stage_workspace_blob(text, uuid, integer);
create function public.stage_workspace_blob(
    p_owner text, p_project uuid, p_revision integer, p_size integer default 2228224
) returns text language plpgsql set search_path = public
as $$
declare
    path text;
    checked_at timestamptz;
begin
    perform pg_advisory_xact_lock(hashtextextended(p_owner, 0));
    perform 1 from workspace_projects where id = p_project and owner_key = p_owner
        and revision = p_revision and expires_at > clock_timestamp() for update;
    if not found then
        raise exception 'project_conflict' using errcode = 'P0001';
    end if;
    if p_size is null or p_size < 1 or p_size > 2228224 then
        raise exception 'snapshot_size' using errcode = 'P0001';
    end if;

    checked_at := clock_timestamp();
    -- Count pending uploads too, so simultaneous saves reserve capacity before writing ZIPs.
    if (select count(*) from workspace_blobs
        where project_id = p_project and retire_at > checked_at) >= 10 then
        raise exception 'version_limit' using errcode = 'P0001';
    end if;
    if p_size + coalesce((
        select sum(b.size_bytes) from workspace_blobs b
        join workspace_projects p on p.id = b.project_id
        where p.owner_key = p_owner
    ), 0) > 33554432 then
        raise exception 'storage_limit' using errcode = 'P0001';
    end if;

    path := p_project::text || '/' || gen_random_uuid()::text || '.zip';
    insert into workspace_blobs(object_path, project_id, size_bytes) values (path, p_project, p_size);
    return path;
end;
$$;

create or replace function public.publish_workspace_blob(
    p_owner text, p_project uuid, p_revision integer, p_path text
) returns public.workspace_projects language plpgsql set search_path = public
as $$
declare project public.workspace_projects;
begin
    select * into project from workspace_projects where id = p_project and owner_key = p_owner
        and revision = p_revision and expires_at > clock_timestamp() for update;
    if not found then
        raise exception 'project_conflict' using errcode = 'P0001';
    end if;
    update workspace_blobs set version = project.revision + 1,
        published_at = clock_timestamp(), retire_at = project.expires_at
        where object_path = p_path and project_id = p_project
            and version is null and retire_at > clock_timestamp();
    if not found then
        raise exception 'project_conflict' using errcode = 'P0001';
    end if;
    update workspace_projects set object_path = p_path, revision = revision + 1
        where id = p_project returning * into project;
    return project;
end;
$$;

create function public.retire_workspace_version(p_owner text, p_project uuid, p_version integer)
returns void language plpgsql set search_path = public
as $$
declare latest integer;
begin
    perform pg_advisory_xact_lock(hashtextextended(p_owner, 0));
    select revision into latest from workspace_projects where id = p_project and owner_key = p_owner
        and expires_at > clock_timestamp() for update;
    if not found or p_version is null or p_version >= latest then
        raise exception 'version_unavailable' using errcode = 'P0001';
    end if;
    update workspace_blobs set retire_at = clock_timestamp()
    where project_id = p_project and version = p_version and retire_at > clock_timestamp();
    if not found then
        raise exception 'version_unavailable' using errcode = 'P0001';
    end if;
end;
$$;

revoke execute on function public.stage_workspace_blob(text, uuid, integer, integer),
    public.retire_workspace_version(text, uuid, integer) from public, anon, authenticated;
grant execute on function public.stage_workspace_blob(text, uuid, integer, integer),
    public.retire_workspace_version(text, uuid, integer) to service_role;

notify pgrst, 'reload schema';

commit;
