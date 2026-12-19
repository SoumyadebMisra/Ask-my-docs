create table public.workspace_projects (
    id uuid primary key default gen_random_uuid(),
    owner_key text not null,
    name text not null check (char_length(name) between 1 and 100),
    created_at timestamptz not null default now(),
    expires_at timestamptz not null default (now() + interval '30 days'),
    revision integer not null default 0,
    object_path text
);

create index workspace_projects_owner_idx on public.workspace_projects (owner_key, expires_at);

create table public.workspace_blobs (
    object_path text primary key,
    project_id uuid not null references public.workspace_projects (id),
    retire_at timestamptz not null default (now() + interval '15 minutes')
);

create index workspace_blobs_retire_idx on public.workspace_blobs (retire_at);
create index workspace_blobs_project_idx on public.workspace_blobs (project_id);

alter table public.workspace_projects enable row level security;
alter table public.workspace_blobs enable row level security;
revoke all on public.workspace_projects, public.workspace_blobs from public, anon, authenticated;
grant select, insert, update, delete on public.workspace_projects, public.workspace_blobs to service_role;

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('ask-docs-projects', 'ask-docs-projects', false, 2228224, array['application/zip'])
on conflict (id) do nothing;

create function public.reserve_workspace(p_owner text, p_name text) returns uuid
language plpgsql set search_path = public
as $$
declare project uuid;
begin
    perform pg_advisory_xact_lock(hashtextextended(p_owner, 0));
    if (select count(*) from workspace_projects
        where owner_key = p_owner and expires_at > now()) >= 5 then
        raise exception 'project_limit' using errcode = 'P0001';
    end if;
    insert into workspace_projects(owner_key, name) values (p_owner, p_name) returning id into project;
    return project;
end;
$$;

create function public.stage_workspace_blob(p_owner text, p_project uuid, p_revision integer)
returns text language plpgsql set search_path = public
as $$
declare path text;
begin
    perform 1 from workspace_projects where id = p_project and owner_key = p_owner
        and revision = p_revision and expires_at > clock_timestamp() for update;
    if not found then
        raise exception 'project_conflict' using errcode = 'P0001';
    end if;
    path := p_project::text || '/' || gen_random_uuid()::text || '.zip';
    insert into workspace_blobs(object_path, project_id) values (path, p_project);
    return path;
end;
$$;

create function public.publish_workspace_blob(
    p_owner text, p_project uuid, p_revision integer, p_path text
) returns public.workspace_projects language plpgsql set search_path = public
as $$
declare project public.workspace_projects;
begin
    select * into project from workspace_projects where id = p_project and owner_key = p_owner
        and revision = p_revision and expires_at > clock_timestamp() for update;
    if not found or project.object_path = p_path then
        raise exception 'project_conflict' using errcode = 'P0001';
    end if;
    update workspace_blobs set retire_at = project.expires_at
        where object_path = p_path and project_id = p_project and retire_at > clock_timestamp();
    if not found then
        raise exception 'project_conflict' using errcode = 'P0001';
    end if;
    update workspace_blobs set retire_at = clock_timestamp()
        where object_path = project.object_path;
    update workspace_projects set object_path = p_path, revision = revision + 1
        where id = p_project returning * into project;
    return project;
end;
$$;

create function public.abandon_empty_workspace(p_owner text, p_project uuid)
returns void language sql set search_path = public
as $$
    update workspace_projects set expires_at = now()
    where owner_key = p_owner and id = p_project and revision = 0;
$$;

create function public.remove_empty_expired_workspaces()
returns void language sql set search_path = public
as $$
    delete from workspace_projects p
    where (p.expires_at <= now() or (p.revision = 0 and p.created_at < now() - interval '20 minutes'))
      and not exists (select from workspace_blobs b where b.project_id = p.id);
$$;

revoke execute on function public.reserve_workspace(text, text),
    public.stage_workspace_blob(text, uuid, integer),
    public.publish_workspace_blob(text, uuid, integer, text),
    public.abandon_empty_workspace(text, uuid),
    public.remove_empty_expired_workspaces() from public, anon, authenticated;
grant execute on function public.reserve_workspace(text, text),
    public.stage_workspace_blob(text, uuid, integer),
    public.publish_workspace_blob(text, uuid, integer, text),
    public.abandon_empty_workspace(text, uuid),
    public.remove_empty_expired_workspaces() to service_role;
