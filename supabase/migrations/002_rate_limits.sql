create table public.workspace_rate_windows (
    scope text not null,
    duration integer not null check (duration in (60, 86400)),
    start_at bigint not null,
    hits integer not null default 0,
    primary key (scope, duration, start_at)
);

alter table public.workspace_rate_windows enable row level security;
revoke all on public.workspace_rate_windows from public, anon, authenticated;
grant select, insert, update, delete on public.workspace_rate_windows to service_role;

create function public.take_workspace_rate(p_limits jsonb)
returns integer language plpgsql set search_path = public
as $$
declare
    bucket record;
    epoch bigint;
    bucket_start bigint;
    retry integer := 0;
begin
    -- Lock all applicable counters in the same order, including the guest-wide counter.
    for bucket in
        select distinct item.scope from jsonb_to_recordset(p_limits)
            as item(scope text, duration integer, maximum integer) order by item.scope
    loop
        perform pg_advisory_xact_lock(hashtextextended('workspace-rate:' || bucket.scope, 0));
    end loop;

    epoch := floor(extract(epoch from clock_timestamp()));
    for bucket in select * from jsonb_to_recordset(p_limits)
        as item(scope text, duration integer, maximum integer)
    loop
        bucket_start := epoch - epoch % bucket.duration;
        if exists (
            select 1 from workspace_rate_windows
            where scope = bucket.scope and duration = bucket.duration
                and start_at = bucket_start and hits >= bucket.maximum
        ) then
            retry := greatest(retry, (bucket_start + bucket.duration - epoch)::integer);
        end if;
    end loop;

    if retry > 0 then
        return retry;
    end if;

    insert into workspace_rate_windows(scope, duration, start_at, hits)
    select item.scope, item.duration, epoch - epoch % item.duration, 1
    from jsonb_to_recordset(p_limits) as item(scope text, duration integer, maximum integer)
    on conflict (scope, duration, start_at)
    do update set hits = workspace_rate_windows.hits + 1;
    return 0;
end;
$$;

create function public.prune_workspace_rates()
returns void language sql set search_path = public
as $$
    delete from workspace_rate_windows
    where start_at + duration < extract(epoch from clock_timestamp()) - 86400;
$$;

revoke execute on function public.take_workspace_rate(jsonb),
    public.prune_workspace_rates() from public, anon, authenticated;
grant execute on function public.take_workspace_rate(jsonb),
    public.prune_workspace_rates() to service_role;
