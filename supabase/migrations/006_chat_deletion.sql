begin;

grant delete on public.workspace_chats to service_role;
notify pgrst, 'reload schema';

commit;
