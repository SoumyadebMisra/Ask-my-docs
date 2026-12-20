# 08 Project versions and upload budgets

## Version history

The initial saved upload and every file update have a numbered version. Select an earlier version in **Version history** to preview its files or choose it for a chat question. Changes apply to the latest version and create a new snapshot.

Each saved project can keep 10 versions, including the current one. Each account can hold 32 MiB of compressed snapshots across its five projects. The server reserves storage quota in Postgres before uploading a new snapshot. A save at the limit leaves the current version intact. Failed or abandoned uploads can temporarily reserve a slot until they expire. Removing a version frees a history slot immediately. Its bytes stay reserved until the hourly cleanup deletes the ZIP. Versions inherit the project's original 30-day expiry.

## Upload budgets

| Tier | Per folder or ZIP | Saved history |
|---|---:|---|
| Guest | 512 KiB | Session only |
| Signed-in member | 2 MiB | 10 versions per saved project and 32 MiB per account |

The folder limit checks byte totals on import and file update. ZIP uploads must fit both before and after decompression, based on the supported text files. Generated saved snapshots allow a small amount of ZIP overhead. These bounds limit what the app accepts and indexes. FastAPI stops reading an upload when it exceeds the account tier budget.

## Rollout and verification

Apply `supabase/migrations/003_project_versions.sql` after migrations 001 and 002, before deploying the workspace. The migration adds history metadata to each surviving current snapshot. Earlier ZIPs already removed by the old cleanup job cannot be recovered. The same cleanup job handles retired and expired versions.

Run the unit suite, then open a staging project, replace a file, then open and query the initial version. Verify the evidence and file preview still use the original snapshot. Check that guest uploads above 512 KiB fail and that the scheduled job removes a retired snapshot from Storage.
