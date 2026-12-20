"""Use Auth0's verified OpenID profile and keep workspace sessions on the server."""

from collections import OrderedDict
from dataclasses import dataclass, field
from secrets import token_urlsafe
from threading import Lock
from time import time
from urllib.parse import urlsplit

from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import HTTPException, Request
from starlette.middleware.sessions import SessionMiddleware
from starlette.responses import RedirectResponse
from streamlit import secrets
from streamlit.errors import StreamlitSecretNotFoundError

from askmydocs.auth import Actor, account
from askmydocs.generation import setting
from askmydocs.service.snapshots import TemporaryProject


@dataclass
class Session:
    actor: Actor
    expires: float
    claims: dict = field(default_factory=dict)
    temporary: TemporaryProject | None = None
    conversations: dict = field(default_factory=dict)
    lock: Lock = field(default_factory=Lock)


class Sessions:
    def __init__(self, secure: bool):
        self.secure = secure
        self.items = OrderedDict()
        self.lock = Lock()
        self.cookie = "ask_docs_workspace"

    def get(self, request: Request) -> Session:
        key = request.cookies.get(self.cookie)
        with self.lock:
            session = self.items.get(key)
            if session is None or session.expires <= time():
                self.items.pop(key, None)
                raise HTTPException(401, "Start a guest session or sign in to continue.")
            self.items.move_to_end(key)
            return session

    def start(self, request: Request, response, claims=None):
        claims = claims or {}
        member = account(claims)
        if claims and member is None:
            raise HTTPException(401, "Auth0 returned an expired or incomplete identity.")
        key = token_urlsafe(32)
        ttl = max(1, min(12 * 3600, int(claims.get("exp", time() + 12 * 3600) - time())))
        session = Session(member or Actor(key, member=False), time() + ttl, claims)
        with self.lock:
            self.items.pop(request.cookies.get(self.cookie), None)
            self.items[key] = session
            while len(self.items) > 128:
                self.items.popitem(last=False)
        response.set_cookie(self.cookie, key, max_age=ttl, secure=self.secure, httponly=True,
                            samesite="lax")
        return session

    def end(self, request: Request, response):
        with self.lock:
            self.items.pop(request.cookies.get(self.cookie), None)
        response.delete_cookie(self.cookie, secure=self.secure, httponly=True, samesite="lax")


def public_profile(session: Session) -> dict:
    def claim(key):
        value = session.claims.get(key)
        return value if isinstance(value, str) else ""

    return {"member": session.actor.member,
            "name": claim("name") or claim("nickname") or claim("email") or "Guest",
            "picture": claim("picture")}


def setup_oidc(app, sessions: Sessions, origin: str) -> bool:
    try:
        config = secrets.get("auth", {})
    except StreamlitSecretNotFoundError:
        config = {}
    domain = setting("AUTH0_DOMAIN").strip()
    metadata = f"https://{domain}/.well-known/openid-configuration" if domain else config.get("server_metadata_url")
    client_id = setting("AUTH0_CLIENT_ID") or config.get("client_id")
    client_secret = setting("AUTH0_CLIENT_SECRET") or config.get("client_secret")
    if not all((metadata, client_id, client_secret)):
        return False
    if not isinstance(metadata, str) or urlsplit(metadata).scheme != "https":
        raise ValueError("Auth0 discovery must use HTTPS.")
    state_key = setting("WORKSPACE_OIDC_SECRET")
    if sessions.secure and not state_key:
        raise ValueError("Set WORKSPACE_OIDC_SECRET for the hosted workspace.")
    app.add_middleware(SessionMiddleware, secret_key=state_key or token_urlsafe(48),
                       session_cookie="ask_docs_oidc", max_age=600, https_only=sessions.secure)
    oauth = OAuth()
    oauth.register(
        "auth0", client_id=client_id, client_secret=client_secret,
        server_metadata_url=metadata,
        client_kwargs={"scope": "openid profile email", "code_challenge_method": "S256",
                       "token_endpoint_auth_method": "client_secret_basic"},
    )
    redirect_uri = origin + "/auth/callback"

    @app.get("/auth/login")
    async def login(request: Request, signup: bool = False):
        params = {"screen_hint": "signup", "prompt": "login"} if signup else {}
        return await oauth.auth0.authorize_redirect(request, redirect_uri, **params)

    @app.get("/auth/callback")
    async def callback(request: Request):
        try:
            token = await oauth.auth0.authorize_access_token(request)
            response = RedirectResponse("/")
            sessions.start(request, response, dict(token["userinfo"]))
            return response
        except (OAuthError, HTTPException, KeyError, ValueError):
            return RedirectResponse("/?auth=failed")

    return True
