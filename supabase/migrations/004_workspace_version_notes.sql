begin;

alter table public.workspace_blobs
    add column note text check (note is null or char_length(note) <= 240);

-- Calling the existing publish routine keeps the revision check and storage accounting.
-- Both changes commit together, including when another editor attempts a concurrent save.
create function public.publish_workspace_blob_with_note(
    p_owner text, p_project uuid, p_revision integer, p_path text, p_note text
) returns public.workspace_projects language plpgsql set search_path = public
as $$
declare project public.workspace_projects;
begin
    project := public.publish_workspace_blob(p_owner, p_project, p_revision, p_path);
    update workspace_blobs set note = nullif(btrim(p_note), '')
    where object_path = p_path and project_id = p_project and version = project.revision;
    return project;
end;
$$;

revoke execute on function public.publish_workspace_blob_with_note(text, uuid, integer, text, text)
    from public, anon, authenticated;
grant execute on function public.publish_workspace_blob_with_note(text, uuid, integer, text, text)
    to service_role;

notify pgrst, 'reload schema';

commit;
