"""Session identity and server-side project permissions."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import time

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError


@dataclass(frozen=True)
class Actor:
    key: str
    member: bool


def configured(*, signup: bool = False) -> bool:
    try:
        config = st.secrets.get("auth", {})
    except StreamlitSecretNotFoundError:
        return False

    credentials = ("server_metadata_url", "client_id", "client_secret")
    if not isinstance(config, Mapping) or not all(
        config.get(field) for field in (*credentials, "cookie_secret", "redirect_uri")
    ):
        return False
    if not signup:
        return True

    provider = config.get("signup", {})
    if not isinstance(provider, Mapping) or not all(provider.get(field) for field in credentials):
        return False
    options = provider.get("authorize_params", {})
    return isinstance(options, Mapping) and options.get("screen_hint") == "signup"


def account(claims: dict, *, now: float | None = None) -> Actor | None:
    issuer, subject, expires = (claims.get(key) for key in ("iss", "sub", "exp"))
    if not isinstance(issuer, str) or not issuer or not isinstance(subject, str) or not subject:
        return None
    if not isinstance(expires, (int, float)) or expires <= (time.time() if now is None else now):
        return None
    # The verified OIDC subject owns projects. Email addresses can change.
    key = sha256(f"{issuer}\0{subject}".encode()).hexdigest()
    return Actor(key, member=True)


def require_member(actor: Actor) -> str:
    if not actor.member:
        raise PermissionError("Sign in to use this project action.")
    return actor.key
