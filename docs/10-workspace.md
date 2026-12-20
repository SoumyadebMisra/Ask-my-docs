# Versioned workspace

The React app calls FastAPI on the same origin. The workspace opens private ZIP snapshots through the existing ownership checks. Existing snapshot IDs, owner keys and file paths are preserved.

## Run the workspace

From the repository root, install the additional dependencies and start the API.

```sh
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn askmydocs.service.api:app --env-file .env --host 127.0.0.1 --port 8000
```

In another terminal, run `npm --prefix web ci` and `npm --prefix web run dev`. Open `http://localhost:5173`. The development server proxies API and Auth0 routes to FastAPI. Copy `.env.example` to `.env` before first launch.

Use the existing Auth0 client and add `http://localhost:5173/auth/callback` as an allowed callback. Authorize new deployment origins explicitly. Set `AUTH0_DOMAIN`, `AUTH0_CLIENT_ID`, and `AUTH0_CLIENT_SECRET` on the server. Auth0 issues the verified issuer and subject used to find existing projects.

For saved projects, set the existing `SUPABASE_URL` and `SUPABASE_SECRET_KEY` on the API server. A guest can import a temporary project without these settings. The API uses the existing upload and storage budgets. Guest projects and guest conversations live in a bounded server session. Private sources and account sessions stay on the application origin.

## Verify the shell

Start as a guest and import a small Markdown folder or ZIP. Open a nested file from the tree, switch appearance, and confirm the file and menu still fit on a narrow screen. With a staging Auth0 and Supabase setup, sign in as the project owner, open a saved project, and browse two existing snapshots. Confirm a different account cannot open either snapshot.

## Scope and evidence

A label such as v2 resolves to a project-qualified snapshot ID on the server. The first confirmed set becomes the chat's default. A later explicit reference is a one-turn override. Scope and pending questions live with the project's conversation, so switching projects cannot carry that selection across. The API rechecks ownership and retention before each query and uses a separate Chroma collection for each version. Earlier turns help interpret follow-ups. Only freshly retrieved passages support the new answer.

Citations carry a snapshot ID, file ID and line range. The preview fetches that specific file from the immutable snapshot, so saving a newer version leaves older links intact. The server returns an unavailable message once a snapshot expires. If generation is disabled, the UI shows the retrieved passages for manual verification.

Run the workspace tests with `.venv/bin/python -m unittest discover -s tests -p test_versioned_workspace.py -v`. They query disposable copies of two versions through FastAPI, including missing versions, retrying an index and opening a cited file. The tests use a small deterministic embedder so they can run offline.

## Chat history

**New chat** creates a separate conversation. The **Chats** list below the file tree opens previous conversations and shows the count for the current project. Each chat keeps its own selected versions, latest 30 question-and-answer turns, and any pending version choice. The first question names the chat. Use the three-dot menu to rename a chat or delete it after confirming. At 10 chats, the server rejects another creation and leaves the current chat open. Deleting a chat frees a slot.

Chats for signed-in members live in Supabase and share the saved project's expiry. Guest chats last for the temporary session. Apply `supabase/migrations/005_workspace_chats.sql` to the target Supabase database before deploying this version of the app. The migration creates a private table, a server-only function that enforces the limit across browser sessions, and a foreign key that removes chats with the project. Apply `supabase/migrations/006_chat_deletion.sql` to grant chat deletion to the FastAPI server role.

Verify that opening another chat leaves the first chat intact, reloading preserves the signed-in history, and an eleventh chat shows an error. Rename a chat and reopen it to verify its messages are still there. Delete a chat, then create one to verify the slot was freed. Chat data from earlier releases lived in application memory and cannot be recovered after that process ends.

## Comparison

Comparisons order snapshots by saved revision and compare adjacent selected versions. Python checks the union of paths to classify file additions, removals and modifications. The source line diff supplies before and after passages, including evidence from the earlier snapshot for a deletion. Retrieval runs separately in each version and helps order changes relevant to the question. File diffs remain visible when generation is disabled. Very large files keep their classification and show that the line preview was shortened.

In the sample fixture, compare v1 and v2. Open the returns diff and inspect the earlier line for the removed exception. The shipping file should be absent from the change list.

## Preview and update files

Open a file from the tree or a citation to preview its text and line numbers. In the latest saved version, signed-in members can replace a file's contents with an uploaded Markdown or text file, remove a file, or add a file using the button at the project root or inside a folder. A replacement keeps the target path. Hover or keyboard-focus a file row in the sidebar to find its replace and remove shortcuts. The shortcuts stay visible on touchscreens. Guests can preview files in their temporary project.

Each confirmation saves one operation as a new immutable snapshot. The server checks ownership, expected revision, UTF-8 text, safe paths and size limits before publishing. A competing save requires reopening the latest version before submitting again. Chroma indexes the complete new snapshot, including unchanged files. If indexing fails, retry that index without creating a version. Chat keeps its current version scope until the user changes it.

The version note field appears only if `WORKSPACE_VERSION_NOTES=true` is set on the server. Apply `supabase/migrations/004_workspace_version_notes.sql` before enabling that setting. With notes disabled, the same file actions save versions using the original publishing RPC.

To verify, replace a file, add a Markdown or text file to a nested folder, and remove it. Check each new version in history. Preview the removed file in the earlier version, then compare the two versions in chat.

## Staging and the public cutover

Use the [deployment guide](11-deployment.md) to build and host the React and FastAPI container. Verify copied snapshots, ownership, and the file-update and save path in staging before changing the public URL.

Browser regression tests use a loopback-only fixture app, disposable snapshots and a deterministic model. They never contact Auth0 or write to Supabase. Build the client, install the Playwright browser and run:

```sh
npm --prefix web ci
npm --prefix web run build
npm --prefix web exec -- playwright install chromium
npm --prefix web run test:browser
```

Use `WORKSPACE_TEST_BROWSER=firefox` after installing Playwright Firefox to exercise the other browser engine.
