"""Disposable browser-test server. Never use this entry point for a deployment."""

import json
from pathlib import Path
from time import time

from fastapi import Response
from starlette.responses import RedirectResponse
from starlette.staticfiles import StaticFiles

from askmydocs.auth import Actor
from askmydocs.service.api import create_app
from askmydocs.service.identity import Session
from askmydocs.service.rag import Indexes
from askmydocs.service.snapshots import Catalog
from test_versioned_workspace import CopiedStore, FixtureModel

ORIGIN = "http://127.0.0.1:8060"


def answer(prompt):
    data = json.loads(prompt.split("\n", 1)[1])
    if data["diff"]:
        return "The deadline changed and the exception was removed. [1] [2]"
    for item in data["evidence"]:
        for days in (30, 45, 60):
            if f"{days} days" in item["passage"]:
                return f'International returns are due within {days} days. [{item["citation"]}]'
    return "I couldn't find that in the documents."


def propose(prompt):
    data = json.loads(prompt.split("Editor input:\n", 1)[1])
    return json.dumps({"replacement": data["contents"].replace("45 days", "60 days")})


app = create_app(
    catalog=Catalog(CopiedStore()), origin=ORIGIN, oidc=False, serve_ui=False,
    indexes=Indexes(model=FixtureModel), generate=lambda: answer, generate_edit=lambda: propose,
)


@app.get("/_fixture/member")
def fixture_member() -> Response:
    sessions = app.state.workspace_sessions
    sessions.items["browser-member"] = Session(
        Actor("owner", True), time() + 600, {"name": "Amelia Chen"},
    )
    response = RedirectResponse("/")
    response.set_cookie(sessions.cookie, "browser-member")
    return response


app.mount("/", StaticFiles(directory=Path(__file__).resolve().parents[1] / "web" / "dist", html=True))
