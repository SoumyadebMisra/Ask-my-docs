begin;

create table public.workspace_chats (
    id uuid primary key default gen_random_uuid(),
    project_id uuid not null references public.workspace_projects(id) on delete cascade,
    created_at timestamptz not null default clock_timestamp(),
    title text not null default 'New chat' check (char_length(title) between 1 and 80),
    state jsonb not null default '{}'::jsonb check (jsonb_typeof(state) = 'object'),
    revision integer not null default 0 check (revision >= 0)
);

create index workspace_chats_project_idx on public.workspace_chats (project_id, created_at, id);

alter table public.workspace_chats enable row level security;
revoke all on public.workspace_chats from public, anon, authenticated;
grant select, insert, update on public.workspace_chats to service_role;

create function public.create_workspace_chat(p_owner text, p_project uuid, p_initial boolean)
returns jsonb language plpgsql set search_path = public
as $$
declare
    chat workspace_chats;
begin
    -- Serialize chat creation for one project, including requests from other sessions.
    perform 1 from workspace_projects
    where id = p_project and owner_key = p_owner and expires_at > now() and revision > 0
    for update;
    if not found then
        raise exception 'chat_project_unavailable';
    end if;

    if p_initial then
        select * into chat from workspace_chats where project_id = p_project order by created_at, id limit 1;
        if found then
            return jsonb_build_object('id', chat.id, 'title', chat.title);
        end if;
    end if;

    if (select count(*) from workspace_chats where project_id = p_project) >= 10 then
        raise exception 'chat_limit';
    end if;

    insert into workspace_chats (project_id) values (p_project) returning * into chat;
    return jsonb_build_object('id', chat.id, 'title', chat.title);
end;
$$;

revoke execute on function public.create_workspace_chat(text, uuid, boolean) from public, anon, authenticated;
grant execute on function public.create_workspace_chat(text, uuid, boolean) to service_role;

notify pgrst, 'reload schema';
commit;
