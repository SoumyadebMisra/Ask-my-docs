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
