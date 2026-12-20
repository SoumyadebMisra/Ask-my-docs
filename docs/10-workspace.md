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
