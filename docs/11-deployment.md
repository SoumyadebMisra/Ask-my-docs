# 11 Deploy React and FastAPI

The repository-root `Dockerfile` is the build entry point. The production container builds React once and serves the compiled assets and API from the same FastAPI process. Browser requests use the app's own origin. The image caches MiniLM during the build so searches can embed documents without contacting Hugging Face at runtime.

## Render staging

The [Render Blueprint](../render.yaml) builds the container from `workspace-deployment`, uses `/api/health` for health checks, and reads Render's public URL as the allowed origin. It uses Render Free for staging, with 512 MB RAM and 0.1 CPU. The deployment check runs the production image with those limits and measures the first query and a warm follow-up. [Render compute plans](https://render.com/docs/compute-plans)

Render Free sleeps after 15 minutes without traffic, and waking it can take about a minute. A restart clears temporary projects, guest chats and indexes. Saved versions remain in Supabase, and their indexes rebuild on demand. [Render Free limits](https://render.com/docs/free)

1. Create a Blueprint in Render using this repository and the `workspace-deployment` branch. Keep its generated `WORKSPACE_OIDC_SECRET` and enter the Auth0 and Supabase values in Render's environment settings.
2. Register the exact Render HTTPS URL plus `/auth/callback` in Auth0. For a custom domain set `WORKSPACE_ORIGIN` to its HTTPS origin. Add the new callback before retiring an old one.
3. Use a separate Supabase project for staging. Apply migrations 001 through 003 and copy disposable project rows and ZIPs with the same owner keys, object paths and revisions. Apply 004 and enable `WORKSPACE_VERSION_NOTES=true` if testing saved notes. Apply 005 before deploying saved chat history and 006 before deploying chat deletion. Configure cleanup for the staging project.
4. Run the guest smoke test against the rendered HTTPS URL. Sign in with the staging owner and try a second account. Compare two copied snapshots, open a citation, save an edit, and query both the old and new versions.
5. Switch the public link only after staging passes. Use the production Supabase configuration for the production service. Keep the previous service available during cutover so you can restore the old link if needed.

```sh
python3 scripts/smoke_workspace.py https://YOUR-SERVICE.onrender.com
```

The smoke test creates a temporary guest project, retrieves its policy using MiniLM and Chroma, checks the evidence, and signs out. It leaves saved projects alone.

## Run the image locally or on another Docker host

```sh
docker build -t doctrail .
docker run --rm --env PORT=8000 --env WORKSPACE_ORIGIN=http://localhost:8000 \
  --publish 8000:8000 doctrail
```

Pass server secrets at runtime using the host's environment or an ignored environment file. The container starts one API worker, even if the host sets a higher concurrency default. Browser sessions, guest uploads, conversation state and Chroma indexes live in that process. Restarts clear them and leave saved ZIPs and metadata in Supabase. Keep staging in passage-search mode unless you have configured a model account and want to verify generation.
