# 05 Private saved projects

Use [Supabase Free](https://supabase.com/pricing) for the catalog and a private Storage bucket. The Free plan includes 1 GB of file storage and can pause inactive projects.

1. Run `supabase/migrations/001_projects.sql` as the project administrator. It creates a private bucket, catalog, snapshot tracking, and the server-only functions.
2. Add root-level `SUPABASE_URL` and `SUPABASE_SECRET_KEY` to Streamlit Secrets. The latter is a server secret key or legacy service role key. Never use it in a browser.
3. Deploy `expire-projects` with `supabase functions deploy expire-projects --no-verify-jwt`. Set an independently generated `PROJECT_CLEANUP_TOKEN` in Edge Function secrets. The function verifies this token itself.
4. Create an hourly Supabase Cron HTTP job that sends a POST to `/functions/v1/expire-projects` with `Authorization: Bearer <PROJECT_CLEANUP_TOKEN>`. Store the token in Supabase Vault. Watch job runs for HTTP 503 and investigate repeated failures. [Scheduling guide](https://supabase.com/docs/guides/functions/schedule-functions)

Signed-in users can name and upload a project, open it again, and see its expiry date. The limit is five active projects per account and the retention is 30 days from upload. Authenticated requests match the verified account owner before every catalog or snapshot access. The stored ZIP is authoritative. A new snapshot is uploaded before its revision becomes current. Reopening rebuilds the session index from the stored files. Expired projects become inaccessible immediately and scheduled cleanup removes their snapshots and metadata.

In staging, open a saved project after restarting Streamlit. Verify a different account cannot find it, attempt concurrent fifth/sixth uploads, and expire a disposable project to verify the cleanup response and storage deletion.

### Schedule the cleanup from SQL

Create Vault secrets named `ask_docs_project_url` and `ask_docs_cleanup_token` in the Supabase dashboard. Then run the following as the project administrator. The cleanup token must match the Edge Function secret.

```sql
select cron.schedule(
  'ask-docs-expire-projects',
  '15 * * * *',
  $$
  select net.http_post(
    url := (select decrypted_secret from vault.decrypted_secrets
            where name = 'ask_docs_project_url') || '/functions/v1/expire-projects',
    headers := jsonb_build_object(
      'Authorization', 'Bearer ' || (select decrypted_secret from vault.decrypted_secrets
                                     where name = 'ask_docs_cleanup_token'),
      'Content-Type', 'application/json'
    ),
    body := '{}'::jsonb
  );
  $$
);
```
