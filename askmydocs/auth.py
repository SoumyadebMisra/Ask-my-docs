"""Session identity and server-side project permissions."""

from dataclasses import dataclass
from hashlib import sha256
import time

@dataclass(frozen=True)
class Actor:
    key: str
    member: bool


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
