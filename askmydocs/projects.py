"""Server-only access to private project ZIPs and their catalog."""

from dataclasses import dataclass
import logging
from urllib.parse import urlsplit

import requests

from askmydocs.auth import Actor, require_member
from askmydocs.settings import setting
from askmydocs.uploads import MAX_BYTES

LOGGER = logging.getLogger(__name__)
BUCKET = "ask-docs-projects"
MAX_SNAPSHOT_BYTES = MAX_BYTES + 128 * 1024


@dataclass(frozen=True)
class Project:
    id: str
    name: str
    expires_at: str
    revision: int
    object_path: str

    @classmethod
    def from_row(cls, row):
        return cls(**{name: row[name] for name in cls.__dataclass_fields__})


@dataclass(frozen=True)
class ProjectVersion:
    version: int
    published_at: str
    size_bytes: int
    object_path: str
    note: str | None = None


class ProjectConflict(ValueError):
    pass


class ChatLimit(ValueError):
    def __init__(self):
        super().__init__("This project already has 10 chats. Open an existing chat to continue.")


class ProjectStore:
    def __init__(self, url: str, key: str, *, version_notes: bool = False):
        self.version_notes = version_notes
        base = urlsplit(url)
        if base.scheme != "https" or not base.hostname or not base.hostname.endswith(".supabase.co"):
            raise ValueError("Set SUPABASE_URL to your hosted Supabase project URL.")
        self.url = url.rstrip("/")
        self.headers = {"apikey": key}
        if not key.startswith("sb_secret_"):
            self.headers["Authorization"] = f"Bearer {key}"

    def _request(self, verb, path, *, extra_headers=None, **kwargs):
        response = requests.request(
            verb, self.url + path, headers={**self.headers, **(extra_headers or {})},
            timeout=(5, 20), **kwargs,
        )
        if not response.ok:
            try:
                message = response.json().get("message")
            except (ValueError, AttributeError):
                message = None
            finally:
                response.close()
            if message == "chat_limit":
                raise ChatLimit()
            if message == "chat_project_unavailable":
                raise ProjectConflict("The project is unavailable or has expired.")
            if message == "project_limit":
                raise ValueError("You already have five saved projects.")
            if message == "project_conflict":
                raise ProjectConflict("This project changed or expired. Reopen it before saving.")
            if message == "version_limit":
                raise ValueError("This project has reached its 10-version limit. Remove an older version before saving.")
            if message == "storage_limit":
                raise ValueError("This account has reached its 32 MiB snapshot limit. Remove an older version and wait for storage cleanup.")
            if message == "version_unavailable":
                raise ValueError("That version is unavailable or is the current version.")
            if message == "snapshot_size":
                raise ValueError("The project ZIP is too large to save.")
            response.raise_for_status()
        return response

    def _rpc(self, name: str, payload: dict):
        response = self._request("POST", f"/rest/v1/rpc/{name}", json=payload)
        return response.json() if response.content else None

    def list_owned(self, actor: Actor, *, project_id: str | None = None) -> list[Project]:
        params = {
            "owner_key": f"eq.{require_member(actor)}",
            "expires_at": "gt.now",
            "revision": "gt.0",
            "order": "created_at.desc",
            "select": "id,name,expires_at,revision,object_path",
        }
        if project_id is not None:
            params["id"] = f"eq.{project_id}"
        rows = self._request("GET", "/rest/v1/workspace_projects", params=params).json()
        return [Project.from_row(row) for row in rows]

    def list_chats(self, project_id: str):
        return self._request("GET", "/rest/v1/workspace_chats", params={
            "project_id": f"eq.{project_id}", "select": "id,title,named:state->named", "order": "created_at.desc,id.desc",
        }).json()

    def create_chat(self, actor: Actor, project_id: str, *, initial: bool):
        return self._rpc("create_workspace_chat", {
            "p_owner": require_member(actor), "p_project": project_id, "p_initial": initial,
        })

    def get_chat(self, project_id: str, chat_id: str):
        rows = self._request("GET", "/rest/v1/workspace_chats", params={
            "project_id": f"eq.{project_id}", "id": f"eq.{chat_id}", "select": "id,title,state,revision",
        }).json()
        return rows[0] if rows else None

    def save_chat(self, project_id: str, chat_id: str, revision: int, title: str, state: dict):
        rows = self._request("PATCH", "/rest/v1/workspace_chats", params={
            "project_id": f"eq.{project_id}", "id": f"eq.{chat_id}", "revision": f"eq.{revision}", "select": "id",
        }, json={"state": state, "title": title, "revision": revision + 1},
            extra_headers={"Prefer": "return=representation"}).json()
        return bool(rows)

    def delete_chat(self, project_id: str, chat_id: str) -> bool:
        rows = self._request("DELETE", "/rest/v1/workspace_chats", params={
            "project_id": f"eq.{project_id}", "id": f"eq.{chat_id}", "select": "id",
        }, extra_headers={"Prefer": "return=representation"}).json()
        return bool(rows)

    def take_rate(self, limits: list[dict]) -> int:
        return self._rpc("take_workspace_rate", {"p_limits": limits})

    def get(self, actor: Actor, project_id: str) -> Project:
        projects = self.list_owned(actor, project_id=project_id)
        if not projects:
            raise ValueError("This project is unavailable or has expired.")
        return projects[0]

    def _versions(self, project: Project, version: int | None = None) -> list[ProjectVersion]:
        params = {
            "project_id": f"eq.{project.id}",
            "retire_at": "gt.now",
            "version": f"eq.{version}" if version is not None else "not.is.null",
            "order": "version.desc",
            "select": "version,published_at,size_bytes,object_path" + (",note" if self.version_notes else ""),
        }
        rows = self._request("GET", "/rest/v1/workspace_blobs", params=params).json()
        return [ProjectVersion(**row) for row in rows]

    def versions(self, actor: Actor, project_id: str) -> list[ProjectVersion]:
        return self._versions(self.get(actor, project_id))

    def _get_version(self, project: Project, version: int) -> ProjectVersion:
        versions = self._versions(project, version)
        if not versions:
            raise ValueError("That project version is unavailable or has expired.")
        return versions[0]

    def current_for_view(self, actor: Actor, project_id: str, version: int | None) -> Project:
        project = self.get(actor, project_id)
        if version is not None:
            self._get_version(project, version)
        return project

    def _download(self, object_path: str) -> bytes:
        path = f"/storage/v1/object/authenticated/{BUCKET}/{object_path}"
        # Bound downloads before accumulating the ZIP in memory.
        with self._request("GET", path, stream=True) as response:
            data = bytearray()
            for chunk in response.iter_content(chunk_size=64 * 1024):
                if len(data) + len(chunk) > MAX_SNAPSHOT_BYTES:
                    raise ValueError("The saved project exceeds the workspace size limit.")
                data.extend(chunk)
        return bytes(data)

    def open(
        self, actor: Actor, project_id: str, *, version: int | None = None,
    ) -> tuple[Project, bytes]:
        project = self.get(actor, project_id)
        path = project.object_path if version is None else self._get_version(project, version).object_path
        return project, self._download(path)

    def remove_version(self, actor: Actor, project_id: str, version: int) -> None:
        self._rpc("retire_workspace_version", {
            "p_owner": require_member(actor), "p_project": project_id, "p_version": version,
        })

    def save(self, actor: Actor, project_id: str, revision: int, data: bytes, *, note: str = "") -> Project:
        if note and not self.version_notes:
            raise ValueError("Version notes are unavailable until the optional notes migration is enabled.")
        if len(data) > MAX_SNAPSHOT_BYTES:
            raise ValueError("The project ZIP is too large to save.")
        args = {"p_owner": require_member(actor), "p_project": project_id, "p_revision": revision}
        path = self._rpc("stage_workspace_blob", {**args, "p_size": len(data)})
        self._request("POST", f"/storage/v1/object/{BUCKET}/{path}", data=data,
                      extra_headers={"Content-Type": "application/zip"})
        publish = {**args, "p_path": path}
        if note:
            row = self._rpc("publish_workspace_blob_with_note", {**publish, "p_note": note})
        else:
            row = self._rpc("publish_workspace_blob", publish)
        return Project.from_row(row)

    def create(self, actor: Actor, name: str, data: bytes) -> Project:
        owner = require_member(actor)
        name = name.strip()
        if not 1 <= len(name) <= 100:
            raise ValueError("Enter a project name of 1 to 100 characters.")
        project_id = self._rpc("reserve_workspace", {"p_owner": owner, "p_name": name})
        try:
            return self.save(actor, project_id, 0, data)
        except Exception:
            try:
                self._rpc("abandon_empty_workspace", {"p_owner": owner, "p_project": project_id})
            except requests.RequestException:
                LOGGER.warning("Could not release an empty project reservation")
            raise


def configured_store() -> ProjectStore | None:
    url, key = setting("SUPABASE_URL").strip(), setting("SUPABASE_SECRET_KEY").strip()
    if not url and not key:
        return None
    if not url or not key:
        raise ValueError("Set SUPABASE_URL and SUPABASE_SECRET_KEY together.")
    return ProjectStore(url, key, version_notes=setting("WORKSPACE_VERSION_NOTES") == "true")
