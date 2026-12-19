from functools import partial
import logging
from pathlib import Path
import re
from urllib.parse import quote, urlsplit
from uuid import uuid4
from weakref import finalize

import chromadb
import requests
import streamlit as st
from sentence_transformers import SentenceTransformer
from httpx import TransportError
from ollama import ResponseError
from openai import APIConnectionError, APIStatusError

from askmydocs.auth import Actor, account, configured, require_member
from askmydocs.answering import answer_from_hits, cited_answer
from askmydocs.chunking import chunk_text
from askmydocs.editing import ai_draft, check_draft, draft_edit
from askmydocs.generation import (
    generate_answer,
    generate_gemini_answer,
    generate_openai_answer,
    model_choices,
    setting,
)
from askmydocs.limits import LimitReached, consume
from askmydocs.projects import MAX_SNAPSHOT_BYTES, configured_store
from askmydocs.uploads import check_upload_size, size_label, upload_budget, zipped_documents
from askmydocs.workspace import Workspace
from askmydocs.vector_store import create_collection, index_folder, replace_source, search

DEMO_FOLDER = Path(__file__).resolve().parent.parent / "company-doc"
MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
LOGGER = logging.getLogger(__name__)


@st.cache_resource
def embedding_model():
    return SentenceTransformer(MODEL_ID, device="cpu")


@st.cache_resource
def chroma_client():
    return chromadb.EphemeralClient()


class DocumentIndex:
    """Own a collection for one browser session."""

    def __init__(self, client):
        name = f"docs-{uuid4().hex}"
        self.collection = create_collection(client, name)
        self.close = finalize(self, client.delete_collection, name=name)


def create_index(workspace: Workspace):
    index = DocumentIndex(chroma_client())
    try:
        count = index_folder(
            workspace.root, index.collection, embedding_model(),
            max_words=100, overlap_words=20, max_chunks=2_000,
        )
    except Exception:
        index.close()
        raise
    return index, count


def build_index(workspace: Workspace, persist=None):
    try:
        index, count = create_index(workspace)
        if persist is not None:
            try:
                workspace.project = persist(workspace)
            except Exception:
                index.close()
                raise
    except Exception:
        workspace.close()
        raise
    old_index = st.session_state.index
    old_workspace = st.session_state.get("workspace")
    st.session_state.update(index=index, workspace=workspace, chunk_count=count,
                            messages=[], draft=None, edit_version=0)
    if old_workspace is not None:
        old_workspace.close()
    if old_index is not None:
        old_index.close()


def refresh_edited_source(workspace, draft):
    old_index = st.session_state.index
    if old_index is not None:
        try:
            st.session_state.chunk_count = replace_source(
                old_index.collection, embedding_model(), draft.source, draft.replacement
            )
            return
        except Exception:
            old_index.close()
            LOGGER.exception("Rebuilding index after an edit")
            st.session_state.update(index=None, chunk_count=0)
    st.session_state.index, st.session_state.chunk_count = create_index(workspace)


def apply_draft(workspace, draft, actor, store):
    require_member(actor)
    if workspace.viewed_version is not None:
        raise ValueError("Open the current version before editing.")
    check_draft(workspace, draft)
    index = st.session_state.index
    if index is None:
        raise ValueError("Rebuild the project index before applying a change.")
    old_ids = index.collection.get(where={"source": draft.source}, include=[])["ids"]
    if index.collection.count() - len(old_ids) + len(chunk_text(draft.replacement, 100, 20)) > 2_000:
        raise ValueError("This edit would exceed the 2,000 passage limit.")
    if project := workspace.project:
        if store is None:
            raise ValueError("Saved project storage is unavailable.")
        snapshot = workspace.archive(replacement=(draft.source, draft.replacement))
        updated = store.save(actor, project.id, project.revision, snapshot)
        try:
            workspace.replace(draft.source, draft.replacement)
        except OSError:
            clear_workspace()
            raise ValueError("The edit was saved. Reopen the project to continue.") from None
        workspace.project = updated
    else:
        workspace.replace(draft.source, draft.replacement)
    st.session_state.update(draft=None, edit_version=st.session_state.edit_version + 1)
    refresh_edited_source(workspace, draft)


def render_editor(workspace, source, generator, actor, store, rate_store):
    require_member(actor)
    with st.expander("Edit file"):
        mode = st.radio("Editing method", ("Manual", "AI"), horizontal=True)
        original = workspace.file(source).read_bytes().decode("utf-8")
        version = st.session_state.edit_version
        field_key = f"{workspace.id}-{source}-{version}"
        try:
            if mode == "Manual":
                with st.form(f"manual-{field_key}"):
                    replacement = st.text_area("File contents", value=original, key=f"text-{field_key}")
                    if st.form_submit_button("Review change"):
                        st.session_state.draft = draft_edit(workspace, source, replacement)
            elif generator is not None:
                with st.form(f"ai-{field_key}"):
                    instruction = st.text_area("Describe the change", max_chars=1_000)
                    if st.form_submit_button("Propose edit"):
                        if instruction.strip():
                            consume(actor, "draft", rate_store)
                        st.session_state.draft = ai_draft(workspace, source, instruction, generator)
            else:
                st.caption("AI edits require an enabled model. Manual edits are available.")

            draft = st.session_state.get("draft")
            if draft and draft.workspace_id == workspace.id and draft.source == source:
                if draft.original == draft.replacement:
                    st.info("There are no changes to apply.")
                else:
                    st.code(draft.diff(), language="diff")
                    if st.button("Apply change"):
                        apply_draft(workspace, draft, actor, store)
                        st.rerun()
                if st.button("Discard draft"):
                    st.session_state.draft = None
                    st.rerun()
        except (ValueError, LimitReached) as error:
            st.error(str(error))
        except Exception:
            LOGGER.exception("Edit operation failed")
            st.error("Could not finish the edit operation. Rebuild the index if needed.")


def editor_generator(provider: str, generator):
    if generator is None:
        return None
    if provider == "local" and urlsplit(st.context.url or "").hostname in (
        "localhost", "127.0.0.1", "::1",
    ):
        return partial(generator, editing=True)
    if provider == "gemini" and setting("ASK_DOCS_HOSTED_AI_EDITS") == "true":
        return partial(generator, editing=True)
    return None


def project_download(workspace, actor):
    require_member(actor)
    return workspace.archive()


def reopen_project(store, actor, project_id, *, version=None):
    project, contents = store.open(actor, project_id, version=version)
    workspace = Workspace(zipped_documents(contents, max_archive_bytes=MAX_SNAPSHOT_BYTES))
    workspace.project = project
    if version is not None and version != project.revision:
        workspace.viewed_version = version
    build_index(workspace)


def render_version_history(workspace, actor, store, rate_store):
    require_member(actor)
    project = workspace.project
    with st.expander("Version history"):
        st.caption("Open an older version to browse, ask questions, or download it. Restoring creates a new version.")
        try:
            versions = {entry.version: entry for entry in store.versions(actor, project.id)}
            if not versions:
                st.info("There are no available snapshots.")
                return
            shown = workspace.viewed_version or project.revision
            selected = st.selectbox(
                "Project version", list(versions),
                index=list(versions).index(shown) if shown in versions else 0,
                key=f"version-{workspace.id}-{project.revision}",
                format_func=lambda value: (
                    f"Version {value}{' · current' if value == project.revision else ''}"
                    f" · {versions[value].published_at[:10]} · {size_label(versions[value].size_bytes)}"
                ),
            )
            if st.button("Open version", disabled=selected == shown):
                consume(actor, "index", rate_store)
                reopen_project(store, actor, project.id, version=selected)
                st.rerun()
            if selected == project.revision:
                return
            if st.button("Restore as new version"):
                consume(actor, "index", rate_store)
                _, contents = store.open(actor, project.id, version=selected)
                restored = Workspace(zipped_documents(contents, max_archive_bytes=MAX_SNAPSHOT_BYTES))
                build_index(restored, lambda _: store.save(actor, project.id, project.revision, contents))
                st.rerun()
            with st.form(f"remove-version-{project.id}-{selected}"):
                confirmed = st.checkbox(f"Permanently remove version {selected}")
                if st.form_submit_button("Remove version"):
                    if not confirmed:
                        st.error("Confirm removal before continuing.")
                        return
                    store.remove_version(actor, project.id, selected)
                    if selected == workspace.viewed_version:
                        clear_workspace()
                    st.rerun()
        except (ValueError, PermissionError, LimitReached) as error:
            st.error(str(error))
        except requests.RequestException:
            LOGGER.warning("Project version request failed")
            st.error("Version history is unavailable right now. Try again.")


def answer_question(question: str, generator, *, provider: str, source: str | None = None):
    hits = search(question, st.session_state.index.collection, embedding_model(), source=source)
    if not hits:
        return "No matching passages were found.", [], []
    if generator is None:
        return "Here are the closest passages from your documents.", [], hits

    try:
        answer, lookup = answer_from_hits(question, hits, generator)
    except ResponseError as error:
        if error.status_code != 402:
            raise
        LOGGER.warning("Ollama Cloud requires plan access or usage credits (status=402)")
        return "Hosted answers are unavailable. Expand Retrieved passages to see the closest matches.", [], hits

    except requests.HTTPError as error:
        if provider != "gemini" or error.response is None or error.response.status_code != 429:
            raise
        LOGGER.warning("Gemini quota or rate limit reached (status=429)")
        return "Gemini is at its usage limit. Expand Retrieved passages to see the closest matches.", [], hits

    # Some models repeat the question on the first line.
    if answer.partition("\n")[0].strip().casefold() == question.casefold():
        answer = answer.partition("\n")[2].strip()
    text, citations = cited_answer(answer, lookup)
    sources = [
        (number, hits[number - 1]) for number in citations
    ]
    return text, sources, hits


def render_answer(text, sources, hits):
    st.text(text)
    for number, hit in sources:
        with st.expander(f"[{number}] {hit['source']}"):
            st.text(hit["text"])
    if hits and not sources:
        with st.expander("Retrieved passages"):
            for hit in hits:
                st.text(f"{hit['source']}\n{hit['text']}")


def clear_workspace():
    for name in ("index", "workspace"):
        if resource := st.session_state.get(name):
            resource.close()
    st.session_state.update(
        index=None, workspace=None, chunk_count=0, messages=[], draft=None,
        upload_version=st.session_state.get("upload_version", 0) + 1,
    )


def session_actor() -> Actor:
    if "guest_id" not in st.session_state:
        st.session_state.guest_id = uuid4().hex
    actor = Actor(st.session_state.guest_id, member=False)
    if configured() and st.user.is_logged_in:
        member = account(st.user.to_dict())
        if member is None:
            clear_workspace()
            st.logout()
        else:
            actor = member
    previous_actor = st.session_state.get("actor")
    if previous_actor is not None and previous_actor != actor:
        clear_workspace()
    st.session_state.actor = actor
    return actor


def render_account_menu():
    profile = st.user.to_dict()
    name = next(
        (value.strip() for key in ("name", "nickname", "preferred_username", "email")
         if isinstance(value := profile.get(key), str) and value.strip()),
        "Account",
    )
    initial = next((letter.upper() for letter in name if letter.isalpha()), "A")
    picture = profile.get("picture")
    photo = "none"
    if isinstance(picture, str) and re.fullmatch(r"https://lh[0-9]+\.googleusercontent\.com/[^\s]+", picture):
        url = quote(picture, safe=":/?&=+%._~-")
        photo = f"url('{url}')"

    # Match Streamlit's top bar and reserve room for the profile beside its native controls.
    st.html(f"""
        <style>
        [data-testid="stToolbar"] > div {{
            width: calc(100% - 3rem);
        }}
        [data-testid="stToolbar"] > div > :last-child {{
            min-width: 0;
        }}
        .st-key-account-toolbar {{
            position: fixed;
            inset: 0 1rem auto auto;
            width: 2.25rem !important;
            height: 3.75rem;
            margin: 0;
            z-index: 999991;
            pointer-events: none;
        }}
        .st-key-account-toolbar [data-testid="stPopoverButton"] {{
            position: relative;
            display: grid;
            place-items: center;
            width: 2.25rem;
            min-width: 0;
            height: 2.25rem;
            min-height: 0;
            padding: 0;
            border-radius: 50%;
            background: color-mix(in srgb, currentColor 12%, transparent);
            pointer-events: auto;
        }}
        /* Keep the picker label available to screen readers without the visible chevron. */
        .st-key-account-toolbar [data-testid="stPopoverButton"] > div {{
            position: absolute;
            width: 1px;
            height: 1px;
            overflow: hidden;
            clip-path: inset(50%);
        }}
        .st-key-account-toolbar [data-testid="stPopoverButton"]::before {{
            content: "{initial}";
            content: "{initial}" / "";
            font-weight: 600;
        }}
        /* The initial remains visible if the photo is missing or fails to load. */
        .st-key-account-toolbar [data-testid="stPopoverButton"]::after {{
            content: "";
            position: absolute;
            inset: 0;
            border-radius: inherit;
            background: center / cover no-repeat {photo};
            pointer-events: none;
        }}
        .st-key-account-toolbar [data-testid="stPopoverButton"]:hover {{
            box-shadow: 0 0 0 3px color-mix(in srgb, currentColor 30%, transparent);
        }}
        .st-key-account-toolbar [data-testid="stPopoverButton"]:focus-visible {{
            outline: 2px solid currentColor;
            outline-offset: 2px;
        }}
        @media print {{
            .st-key-account-toolbar {{ display: none; }}
        }}
        </style>
    """)
    with st.container(
        key="account-toolbar", width="content", horizontal=True, vertical_alignment="center",
    ):
        with st.popover("Account options", type="tertiary"):
            st.text(name)
            if st.button("Sign out", icon=":material/logout:", width="stretch"):
                clear_workspace()
                st.logout()


def render_guest_entry():
    guest = st.session_state.get("continue_as_guest")
    login_enabled = configured()
    signup_enabled = login_enabled and configured(signup=True)
    if login_enabled or not guest:
        login_column, signup_column = st.columns(2)
        if login_column.button("Log in", type="primary", disabled=not login_enabled, width="stretch"):
            clear_workspace()
            st.login()
        if signup_column.button("Sign up", disabled=not signup_enabled, width="stretch"):
            clear_workspace()
            st.login("signup")

    if guest:
        st.sidebar.caption("Guest · temporary projects and questions")
        return

    if not login_enabled:
        st.info("Account access is unavailable. You can still ask questions as a guest.")
    elif not signup_enabled:
        st.caption("New account registration is unavailable.")
    else:
        st.caption("Log in or sign up to edit and save projects.")
    if st.button("Continue as guest"):
        st.session_state.continue_as_guest = True
        st.rerun()
    st.stop()


def run():
    st.set_page_config(page_title="Ask My Docs", page_icon="📚", layout="centered")
    if "index" not in st.session_state:
        st.session_state.update(index=None, workspace=None, chunk_count=0, messages=[], upload_version=0)

    actor = session_actor()
    if actor.member:
        render_account_menu()
    st.title("Ask My Docs")
    st.caption("Upload Markdown and text files, then ask questions about what they say.")
    if not actor.member:
        render_guest_entry()
    try:
        rate_store = configured_store()
    except ValueError:
        st.error("Projects are unavailable. Check the storage configuration.")
        st.stop()
    store = rate_store if actor.member else None
    upload_limit = upload_budget(member=actor.member)
    current = st.session_state.workspace
    if current is not None and current.project is not None:
        try:
            if store is None:
                raise PermissionError()
            latest = store.current_for_view(actor, current.project.id, current.viewed_version)
            if current.viewed_version is not None:
                current.project = latest
            elif latest.revision != current.project.revision:
                clear_workspace()
                st.info("This project changed in another session. Open it again.")
        except (PermissionError, ValueError, requests.RequestException):
            clear_workspace()
            st.warning("The saved project could not be verified. Open it again when available.")

    api_keys = {
        "openai": setting("OPENAI_API_KEY").strip(),
        "cloud": setting("OLLAMA_API_KEY").strip(),
        "gemini": setting("GEMINI_API_KEY").strip(),
    }
    default_provider = setting("ASK_DOCS_BACKEND", "openai" if api_keys["openai"] else "local")
    labels = {
        "local": "Local Ollama", "cloud": "Ollama Cloud", "openai": "OpenAI",
        "gemini": "Gemini", "search": "Passage search",
    }
    if default_provider not in labels:
        default_provider = "local"
    providers = [default_provider]
    if default_provider not in ("gemini", "search"):
        providers.extend(name for name in ("cloud", "openai", "gemini") if name != default_provider)

    with st.sidebar:
        provider = st.selectbox("Answer provider", providers, format_func=labels.__getitem__)
        api_key = api_keys.get(provider, "")
        answer_enabled = provider == "local" or bool(api_key)
        models = model_choices(provider=provider) if provider != "search" else ()
        answer_model = None
        if models:
            answer_model = st.selectbox(
                "Answer model",
                models,
                key=f"{provider}_answer_model",
                disabled=not answer_enabled,
                help="Applies to the next question. Your documents stay indexed.",
            )
        st.header("Documents")
        project_name = ""
        project_to_open = None
        if store is not None:
            try:
                saved_projects = {project.id: project for project in store.list_owned(actor)}
            except requests.RequestException:
                saved_projects = {}
                st.warning("Saved projects are unavailable right now.")
            if saved_projects:
                saved_id = st.selectbox(
                    "Saved projects", list(saved_projects),
                    format_func=lambda value: (
                        f"{saved_projects[value].name} · expires "
                        f"{saved_projects[value].expires_at[:10]}"
                    ),
                )
                if st.button("Open saved project"):
                    project_to_open = saved_id
            project_name = st.text_input("Name for new saved project", max_chars=100)
        st.caption(f"{size_label(upload_limit)} per project for this account tier.")
        upload_type = st.radio("Upload type", ["Folder", "ZIP file"], horizontal=True)
        version = st.session_state.upload_version
        widget_limit = 2 if actor.member else 1
        if upload_type == "Folder":
            files = st.file_uploader(
                "Choose a folder", type=["md", "txt"], accept_multiple_files="directory",
                key=f"folder-{version}", max_upload_size=widget_limit,
            )
            archive = None
        else:
            archive = st.file_uploader(
                "Choose a ZIP archive", type=["zip"], key=f"zip-{version}", max_upload_size=widget_limit,
            )
            files = []

        index_clicked = st.button("Index documents", type="primary", disabled=not (archive or files))
        demo_clicked = st.button("Try sample documents")
        if st.session_state.get("workspace") and st.button("Clear documents"):
            clear_workspace()
            st.rerun()

    generator = None
    if answer_enabled and answer_model in models:
        if provider == "openai":
            generator = partial(generate_openai_answer, model=answer_model, api_key=api_key)
        elif provider == "gemini":
            generator = partial(generate_gemini_answer, model=answer_model, api_key=api_key)
        else:
            generator = partial(generate_answer, model=answer_model, cloud=provider == "cloud", api_key=api_key)

    if project_to_open:
        try:
            with st.spinner("Opening saved project…"):
                consume(actor, "index", rate_store)
                reopen_project(store, actor, project_to_open)
        except (ValueError, LimitReached) as error:
            st.error(str(error))
        except Exception:
            LOGGER.exception("Could not open saved project")
            st.error("Could not open the saved project. Try again.")

    if index_clicked or demo_clicked:
        try:
            with st.spinner("Indexing documents…"):
                consume(actor, "index", rate_store)
                if demo_clicked:
                    documents = (
                        (path.relative_to(DEMO_FOLDER).as_posix(), path.read_bytes())
                        for path in DEMO_FOLDER.rglob("*") if path.is_file()
                    )
                elif archive is not None:
                    check_upload_size(archive.size, upload_limit)
                    documents = zipped_documents(
                        archive.getvalue(), max_archive_bytes=upload_limit, max_bytes=upload_limit
                    )
                else:
                    check_upload_size(sum(file.size for file in files), upload_limit)
                    documents = ((file.name, file.getvalue()) for file in files)
                if store is not None and not demo_clicked:
                    if not project_name.strip():
                        raise ValueError("Enter a name for the saved project.")
                    build_index(Workspace(documents, max_bytes=upload_limit),
                                lambda ws: store.create(actor, project_name, ws.archive()))
                else:
                    build_index(Workspace(documents, max_bytes=upload_limit))
        except (ValueError, LimitReached) as error:
            st.error(str(error))
        except Exception:
            LOGGER.exception("Document indexing failed")
            st.error("Indexing failed. Check that the embedding model is available and try again.")

    if st.session_state.index is None:
        st.info("Choose a folder or ZIP in the sidebar, or try the sample documents.")
    else:
        st.sidebar.caption(f"{st.session_state.chunk_count} passages indexed")

    if provider == "search":
        st.caption("Questions return matching passages from your documents.")
    elif generator is None:
        st.caption(f"Passage search mode. Configure an API key for {labels[provider]} to generate answers.")
    elif provider == "gemini":
        st.warning("Use public or sample documents only. Gemini receives your question and retrieved passages.")
    elif provider != "local":
        st.caption(f"{labels[provider]} receives your question and the retrieved passages.")

    source = None
    if workspace := st.session_state.get("workspace"):
        shown_version = None
        if workspace.project:
            shown_version = workspace.viewed_version or workspace.project.revision
            st.caption(f"{workspace.project.name} · Version {shown_version} · "
                       f"Expires {workspace.project.expires_at[:10]} UTC")
            if actor.member and store is not None:
                render_version_history(workspace, actor, store, rate_store)
        with st.expander("Project files", expanded=True):
            selected = st.selectbox("File", workspace.files(), key=f"file-{workspace.id}")
            if selected:
                file = workspace.file(selected)
                st.caption("Markdown · Preview or ask about this file" if file.suffix.lower() == ".md"
                           else "Text · Preview or ask about this file")
                st.code(file.read_text(encoding="utf-8"), language=None, wrap_lines=True)
                if st.checkbox("Ask about this file only", key=f"scope-{workspace.id}"):
                    source = selected
        if selected and actor.member:
            if workspace.viewed_version is None:
                render_editor(workspace, selected, editor_generator(provider, generator), actor, store, rate_store)
            else:
                st.info("This is a read-only historical version.")
            filename = f"project-v{shown_version}.zip" if shown_version else "project.zip"
            st.download_button("Download project ZIP", project_download(workspace, actor), filename)
        if st.session_state.index is None and st.button("Rebuild index"):
            try:
                consume(actor, "index", rate_store)
                st.session_state.index, st.session_state.chunk_count = create_index(workspace)
                st.rerun()
            except LimitReached as error:
                st.error(str(error))
            except Exception:
                LOGGER.exception("Project index rebuild failed")
                st.error("Could not rebuild the index. Try again.")

    for question, text, sources, hits in st.session_state.messages:
        with st.chat_message("user"):
            st.text(question)
        with st.chat_message("assistant"):
            render_answer(text, sources, hits)

    question = st.chat_input(
        "Ask something about these documents", disabled=st.session_state.index is None,
        max_chars=1000,
    )
    if question and question.strip():
        question = question.strip()
        with st.chat_message("user"):
            st.text(question)
        with st.chat_message("assistant"):
            try:
                with st.spinner("Searching your documents…"):
                    try:
                        consume(actor, "ask", rate_store)
                    except requests.RequestException:
                        st.error("Question limits could not be verified. Try again shortly.")
                        return
                    text, sources, hits = answer_question(question, generator, provider=provider, source=source)
            except LimitReached as error:
                st.warning(str(error))
            except (ResponseError, APIStatusError, requests.HTTPError) as error:
                if isinstance(error, (ResponseError, APIStatusError)):
                    status = error.status_code
                else:
                    status = error.response.status_code if error.response is not None else None
                label = labels[provider]
                LOGGER.warning("%s rejected the answer request (status=%s)", label, status)
                if provider != "local" and status in (401, 403):
                    st.error(f"{label} rejected access. Check the API key and model access in Streamlit secrets.")
                elif status == 404:
                    st.error(f"{label} could not find the model {answer_model}.")
                elif status == 429:
                    st.error(f"{label} has reached a rate or usage limit. Check your account and try again later.")
                else:
                    st.error(f"{label} could not generate an answer. Try again later.")
            except (requests.RequestException, APIConnectionError, ConnectionError, TransportError, KeyError) as error:
                label = labels[provider]
                LOGGER.warning("%s answer failed (error=%s)", label, type(error).__name__)
                if provider == "local":
                    st.error("Could not reach local Ollama. Start it and try again.")
                else:
                    st.error(f"Could not get a response from {label}. Try again later.")
            else:
                render_answer(text, sources, hits)
                st.session_state.messages.append((question, text, sources, hits))
