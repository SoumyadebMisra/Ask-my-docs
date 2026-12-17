# 08 Project versions and upload budgets

## Version history

The initial saved upload and every approved edit have a numbered version. Open a saved project and expand **Version history**. Earlier versions are read-only and support preview, questions, and ZIP download. **Restore as new version** copies the selected snapshot into a new current version. The previous current version remains available. The owner can explicitly remove an older version to free space. The current version cannot be removed.

Each saved project can keep 10 versions, including the current one. Each account can hold 32 MiB of compressed snapshots across its five projects. The server reserves storage quota in Postgres before uploading a new snapshot. A save at the limit leaves the current version intact. Failed or abandoned uploads can temporarily reserve a slot until they expire. Removing a version frees a history slot immediately. Its bytes stay reserved until the hourly cleanup deletes the ZIP. Versions inherit the project's original 30-day expiry.

## Upload budgets

| Tier | Per folder or ZIP | Saved history |
|---|---:|---|
| Guest | 512 KiB | Session only |
| Signed-in member | 2 MiB | 10 versions per saved project and 32 MiB per account |

The folder limit checks byte totals on import and edit. ZIP uploads must fit both before and after decompression, based on the supported text files. Generated saved snapshots allow a small amount of ZIP overhead. These bounds limit what the app accepts and indexes. Streamlit still buffers upload data before the application-level aggregate check runs.

## Rollout and verification

Apply `supabase/migrations/003_project_versions.sql` after migrations 001 and 002, before deploying this app to Streamlit. The migration adds history metadata to each surviving current snapshot. Earlier ZIPs already removed by the old cleanup job cannot be recovered. The same cleanup job handles retired and expired versions.

Run the unit suite, then open a staging project, make an edit, open the initial version, and restore it. Confirm search and export use the viewed version and that the restored copy gets a new number. Check that guest uploads above 512 KiB fail and that the scheduled job removes a retired snapshot from Storage.
