"""Same-origin API for the React workspace."""

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from requests import RequestException
from starlette.staticfiles import StaticFiles

from askmydocs.generation import setting
from askmydocs.limits import LimitReached, consume
from askmydocs.projects import ProjectConflict, configured_store
from askmydocs.service.edit_api import register_edit_routes
from askmydocs.service.identity import Sessions, public_profile, setup_oidc
from askmydocs.service.query_api import register_query_routes, selected_version
from askmydocs.service.rag import IndexUnavailable
from askmydocs.service.snapshots import Catalog, Unavailable, file_id, project_summary, version_summary
from askmydocs.uploads import check_upload_size, upload_budget


class ProjectName(BaseModel):
    name: str = Field(min_length=1, max_length=100)


def create_app(*, catalog=None, origin=None, oidc=True, serve_ui=True, indexes=None, generate=None, generate_edit=None):
    origin = (origin or setting("WORKSPACE_ORIGIN", "http://localhost:5173")).rstrip("/")
    app = FastAPI(title="Ask My Docs workspace", docs_url=None, redoc_url=None, openapi_url=None)
    catalog = catalog or Catalog(configured_store())
    sessions = Sessions(secure=origin.startswith("https://"))
    app.state.workspace_sessions = sessions
    auth_enabled = setup_oidc(app, sessions, origin) if oidc else False

    @app.middleware("http")
    async def guard_requests(request, call_next):
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            if request.headers.get("origin") != origin:
                return JSONResponse({"detail": "Open the workspace at its configured origin."}, 403)
            # The proxy also applies a body cap before parsing user JSON.
            limit = 13 * 1024 * 1024
            length = request.headers.get("content-length")
            if (request.headers.get("content-type", "").startswith("application/json") and length is None):
                return JSONResponse({"detail": "Send a bounded JSON request."}, 411)
            if length and (len(length) > 8 or not length.isdecimal() or int(length) > limit):
                return JSONResponse({"detail": "The request is too large."}, 413)
        response = await call_next(request)
        if request.url.path.startswith(("/api/", "/auth/")):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(Unavailable)
    def unavailable(_request, error):
        return JSONResponse({"detail": str(error)}, 404)

    @app.exception_handler(ValueError)
    def validation(_request, error):
        return JSONResponse({"detail": str(error)}, 400)

    @app.exception_handler(PermissionError)
    def forbidden(_request, error):
        return JSONResponse({"detail": str(error)}, 403)

    @app.exception_handler(RequestException)
    def storage_failed(_request, _error):
        return JSONResponse({"detail": "Project storage is unavailable. Try again."}, 503)

    @app.exception_handler(ProjectConflict)
    def conflict(_request, error):
        return JSONResponse({"detail": str(error)}, 409)

    @app.exception_handler(IndexUnavailable)
    def index_failed(_request, error):
        return JSONResponse({"detail": str(error), "version_id": error.version.id}, 503)

    @app.exception_handler(LimitReached)
    def limited(_request, error):
        return JSONResponse({"detail": str(error)}, 429, headers={"Retry-After": str(error.seconds)})

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/session")
    def profile(request: Request):
        try:
            session = sessions.get(request)
        except HTTPException:
            return {"actor": None, "auth_enabled": auth_enabled, "storage_enabled": catalog.store is not None}
        return {"actor": public_profile(session), "auth_enabled": auth_enabled,
                "storage_enabled": catalog.store is not None}

    @app.post("/api/session/guest")
    def guest(request: Request, response: Response):
        return public_profile(sessions.start(request, response))

    @app.post("/api/session/logout")
    def logout(request: Request, response: Response):
        sessions.end(request, response)
        return {"ok": True}

    @app.get("/api/projects")
    def projects(request: Request):
        session = sessions.get(request)
        return [project_summary(p) for p in catalog.projects(session.actor, session.temporary)]

    @app.post("/api/projects", status_code=201)
    async def upload(request: Request, name: str):
        session = sessions.get(request)
        name = ProjectName(name=name.strip()).name
        data = bytearray()
        async for chunk in request.stream():
            check_upload_size(len(data) + len(chunk), upload_budget(member=session.actor.member))
            data.extend(chunk)

        def create():
            with session.lock:
                consume(session.actor, "index", catalog.store)
                project, temporary = catalog.create(session.actor, name, bytes(data))
                if temporary is not None:
                    session.temporary = temporary
                    session.conversations.clear()
                return project_summary(project)

        return await run_in_threadpool(create)

    @app.get("/api/projects/{project_id}")
    def versions(request: Request, project_id: str):
        session = sessions.get(request)
        project, available = catalog.versions(session.actor, project_id, session.temporary)
        return {"project": project_summary(project), "versions": [version_summary(v) for v in available]}

    @app.get("/api/projects/{project_id}/versions/{snapshot_id}/files")
    def files(request: Request, project_id: str, snapshot_id: str):
        session = sessions.get(request)
        project, available = catalog.versions(session.actor, project_id, session.temporary)
        version = selected_version(available, snapshot_id)
        documents = catalog.load(session.actor, project, version, session.temporary)
        return [{"id": file_id(path), "path": path} for path in documents]

    @app.get("/api/projects/{project_id}/versions/{snapshot_id}/files/{source_id}")
    def file(request: Request, project_id: str, snapshot_id: str, source_id: str):
        session = sessions.get(request)
        project, available = catalog.versions(session.actor, project_id, session.temporary)
        version = selected_version(available, snapshot_id)
        documents = catalog.load(session.actor, project, version, session.temporary)
        for path, text in documents.items():
            if file_id(path) == source_id:
                return {"id": source_id, "path": path, "text": text, "version": version_summary(version)}
        raise Unavailable("This file does not exist in the selected version.")

    indexes = register_query_routes(app, sessions, catalog, indexes=indexes, generate=generate)
    register_edit_routes(app, sessions, catalog, indexes, generate_edit=generate_edit)

    ui = Path(__file__).resolve().parents[2] / "web" / "dist"
    if serve_ui and ui.is_dir():
        app.mount("/", StaticFiles(directory=ui, html=True), name="workspace")
    return app


app = create_app()
