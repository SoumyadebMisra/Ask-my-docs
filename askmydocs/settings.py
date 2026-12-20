"""Server settings shared by the API, storage and model providers."""

import os
from urllib.parse import urlsplit


def setting(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def workspace_origin(explicit: str | None = None) -> str:
    origin = explicit or setting("WORKSPACE_ORIGIN") or setting("RENDER_EXTERNAL_URL") or "http://localhost:5173"
    origin = origin.rstrip("/")
    parsed = urlsplit(origin)
    if (
        parsed.scheme not in ("http", "https") or not parsed.hostname
        or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment
    ):
        raise ValueError("Set WORKSPACE_ORIGIN to the app's origin, with no path, query or fragment.")
    return origin
