# Versioned workspace

The React app calls FastAPI on the same origin. It opens the same private ZIPs as Streamlit through the existing ownership checks. This lets you try the workspace on a separate URL without changing the public Streamlit deployment or copying every file into a new database.

## Run the workspace

From the repository root, install the additional dependencies and start the API.

```sh
.venv/bin/python -m pip install -r requirements-workspace.txt
.venv/bin/python -m uvicorn askmydocs.service.api:app --host 127.0.0.1 --port 8000
```

In another terminal, run `npm --prefix web ci` and `npm --prefix web run dev`. Open `http://localhost:5173`. The development server proxies API and Auth0 routes to FastAPI. The Streamlit entry point remains `app.py`.

Use the existing Auth0 client and add `http://localhost:5173/auth/callback` as an allowed callback. Authorize new deployment origins explicitly. The API accepts the existing local Auth0 configuration in Streamlit secrets, or `AUTH0_DOMAIN`, `AUTH0_CLIENT_ID`, and `AUTH0_CLIENT_SECRET` on the server. Auth0 issues the verified issuer and subject used to find existing projects. The workspace keeps its own session cookie, so signing into one UI does not automatically sign into the other.

For saved projects, set the existing `SUPABASE_URL` and `SUPABASE_SECRET_KEY` on the API server. A guest can import a temporary project without these settings. The API uses the existing upload and storage budgets. Guest projects and workspace conversations live in a bounded server session. Private sources and account sessions stay on the application origin.

## Verify the shell

Start as a guest and import a small Markdown folder or ZIP. Open a nested file from the tree, switch appearance, and confirm the file and menu still fit on a narrow screen. With a staging Auth0 and Supabase setup, sign in as the project owner, open a saved project, and browse two existing snapshots. Confirm a different account cannot open either snapshot.

## Scope and evidence

A label such as v2 resolves to a project-qualified snapshot ID on the server. The first confirmed set becomes the chat's default. A later explicit reference is a one-turn override. Scope and pending questions live with the project's conversation, so switching projects cannot carry that selection across. The API rechecks ownership and retention before each query and uses a separate Chroma collection for each version. Earlier turns help interpret follow-ups. Only freshly retrieved passages support the new answer.

Citations carry a snapshot ID, file ID and line range. The preview fetches that specific file from the immutable snapshot, so saving a newer version leaves older links intact. The server returns an unavailable message once a snapshot expires. If generation is disabled, the UI shows the retrieved passages for manual verification.

Run the workspace tests with `.venv/bin/python -m unittest discover -s tests -p test_versioned_workspace.py -v`. They query disposable copies of two versions through FastAPI, including missing versions, retrying an index and opening a cited file. The tests use a small deterministic embedder so they can run offline.

## Comparison

Comparisons order snapshots by saved revision and compare adjacent selected versions. Python checks the union of paths to classify file additions, removals and modifications. The source line diff supplies before and after passages, including evidence from the earlier snapshot for a deletion. Retrieval runs separately in each version and helps order changes relevant to the question. File diffs remain visible when generation is disabled. Very large files keep their classification and show that the line preview was shortened.

In the sample fixture, compare v1 and v2. Open the returns diff and inspect the earlier line for the removed exception. The shipping file should be absent from the change list.

## Drafts and saving

Click **Edit this file** in a preview to carry its citation into the editor. When the citation is historical, choose that snapshot as the draft base or open the latest file. The left file tree continues to browse whichever saved version you selected. The draft stays in the browser session while you switch modes or projects. Opening a different file in the same project asks before discarding an unsaved draft.

Review compares the proposed whole snapshot against the latest saved revision, so reverting newer files is visible even when you touched only one file. Saving checks the expected revision on the server and again in the existing storage publish transaction. If the revision changed, the draft stays open for another review. The new ZIP is stored before the index is built. If indexing fails, retry the index for that version without saving another copy. Rebuilding includes all unchanged files because it reads the whole snapshot.

For optional notes, apply `supabase/migrations/004_workspace_version_notes.sql` on a staging copy and set `WORKSPACE_VERSION_NOTES=true` on FastAPI. The additive migration leaves older notes null and keeps the Streamlit publishing RPC available. Verify an existing copy can be opened in both apps before enabling notes on shared storage.

## Edit requests in chat

Imperative requests such as “Edit this document to clarify the return window” enter Edit mode for members. A named file or the open preview supplies the target, or the user chooses a file. Exploratory questions such as “How would you edit this?” stay in Query mode. Explicit references in the request are carried into the AI panel and rechecked before the model receives passages from them.

The proposal uses the current draft, selected text if any, the user's instruction and bounded reference passages. The model returns a replacement for one file. **Apply proposal** changes only the draft, **Discard proposal** closes the suggestion, and **Save as vN** publishes a reviewed snapshot. If the draft changes while a proposal is visible, request a new proposal before applying it.

For local AI editing use `ASK_DOCS_BACKEND=local` with Ollama on localhost. For hosted Gemini editing set `ASK_DOCS_BACKEND=gemini`, the server-side API key and `ASK_DOCS_HOSTED_AI_EDITS=true` where permitted. With generation disabled, manual editing, comparisons and passage retrieval still work.

## Staging and the public cutover

Build with `docker build -f Dockerfile.workspace -t ask-my-docs-workspace .`. Run the image with your staging environment on port 8000. It serves the React build and FastAPI from one origin. Only the server receives the model provider and storage credentials.

Use a single API worker for this first deployment. Sessions, temporary uploads, conversation scope and the Chroma cache are process-local. A restart clears those, while saved project ZIPs and the version catalog remain in Supabase. The API rebuilds indexes from snapshots. An instance must have room for the CPU embedding model and its cache. Confirm memory usage while indexing the largest supported upload in staging.

Before connecting the workspace to a shared store:

1. Copy a disposable set of existing project catalog rows and ZIPs to a separate staging Supabase project, preserving project IDs, owner keys, object paths, and revision numbers. Use migrations 001 through 003 there if the target does not have them yet. Apply 004 and optionally enable `WORKSPACE_VERSION_NOTES=true`. Keep the cleanup function scheduled in the correct environment.
2. Set `WORKSPACE_ORIGIN` to the staging HTTPS URL and `WORKSPACE_OIDC_SECRET` to a new random secret. Set Auth0 and Supabase settings on the server. Add the exact staging `/auth/callback` URL in Auth0. Reuse the same Auth0 tenant and connections so existing issuer and subject keys still match.
3. Run the smoke scenario with two authorized accounts and a guest. Confirm the v1 and v2 copies match Streamlit, Google and password sign-in open the correct account, and the guest cannot save. Save a disposable v3 and verify the original two source links still open. Check refresh behavior, index retry, and mobile navigation. Serve through HTTPS with a request body limit of 13 MiB.
4. Keep the public Streamlit app pointed at its existing branch and entry point during verification. Switch traffic only after staging passes. To roll back, route visitors back to Streamlit. Its RPC and version history remain compatible with snapshots produced by this workspace.

Browser regression tests use a loopback-only fixture app, disposable snapshots and a deterministic model. They never contact Auth0 or write to Supabase. Build the client, install the Playwright browser and run:

```sh
npm --prefix web ci
npm --prefix web run build
npm --prefix web exec -- playwright install chromium
npm --prefix web run test:browser
```

Use `WORKSPACE_TEST_BROWSER=firefox` after installing Playwright Firefox to exercise the other browser engine.
