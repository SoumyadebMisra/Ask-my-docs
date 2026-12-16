from functools import partial
import logging
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4
from weakref import finalize

import chromadb
import requests
import streamlit as st
from sentence_transformers import SentenceTransformer
from httpx import TransportError
from ollama import ResponseError
from openai import APIConnectionError, APIStatusError

from askmydocs.auth import Actor, account, configured
from askmydocs.answering import answer_from_hits, cited_answer
from askmydocs.editing import ai_draft, check_draft, draft_edit
from askmydocs.generation import (
    generate_answer,
    generate_gemini_answer,
    generate_openai_answer,
    model_choices,
    setting,
)
from askmydocs.uploads import zipped_documents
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


def build_index(workspace: Workspace):
    try:
        index, count = create_index(workspace)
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


def apply_draft(workspace, draft):
    check_draft(workspace, draft)
    workspace.replace(draft.source, draft.replacement)
    st.session_state.update(draft=None, edit_version=st.session_state.edit_version + 1)
    refresh_edited_source(workspace, draft)


def render_editor(workspace, source, generator):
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
                        apply_draft(workspace, draft)
                        st.rerun()
                if st.button("Discard draft"):
                    st.session_state.draft = None
                    st.rerun()
        except ValueError as error:
            st.error(str(error))
        except Exception:
            LOGGER.exception("Edit operation failed")
            st.error("Could not finish the edit operation. Rebuild the index if needed.")


def local_edit_enabled() -> bool:
    return (
        setting("ASK_DOCS_DEV_EDIT") == "true"
        and urlsplit(st.context.url or "").hostname in ("localhost", "127.0.0.1", "::1")
    )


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


def render_auth(actor: Actor):
    if not configured():
        return
    if actor.member:
        if st.sidebar.button("Sign out"):
            clear_workspace()
            st.logout()
    elif st.sidebar.button("Sign in or create account"):
        clear_workspace()
        st.login()


def run():
    st.set_page_config(page_title="Ask My Docs", page_icon="📚", layout="centered")
    st.title("Ask My Docs")
    st.caption("Upload Markdown and text files, then ask questions about what they say.")

    if "index" not in st.session_state:
        st.session_state.update(index=None, workspace=None, chunk_count=0, messages=[], upload_version=0)

    actor = session_actor()
    render_auth(actor)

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
        upload_type = st.radio("Upload type", ["Folder", "ZIP file"], horizontal=True)
        version = st.session_state.upload_version
        if upload_type == "Folder":
            files = st.file_uploader(
                "Choose a folder", type=["md", "txt"], accept_multiple_files="directory",
                key=f"folder-{version}",
            )
            archive = None
        else:
            archive = st.file_uploader("Choose a ZIP archive", type=["zip"], key=f"zip-{version}")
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

    if index_clicked or demo_clicked:
        try:
            with st.spinner("Indexing documents…"):
                if demo_clicked:
                    documents = (
                        (path.relative_to(DEMO_FOLDER).as_posix(), path.read_bytes())
                        for path in DEMO_FOLDER.rglob("*") if path.is_file()
                    )
                else:
                    documents = (
                        zipped_documents(archive.getvalue()) if archive is not None
                        else ((file.name, file.getvalue()) for file in files)
                    )
                build_index(Workspace(documents))
        except ValueError as error:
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
        with st.expander("Project files", expanded=True):
            selected = st.selectbox("File", workspace.files(), key=f"file-{workspace.id}")
            if selected:
                file = workspace.file(selected)
                st.caption("Markdown · Preview or ask about this file" if file.suffix.lower() == ".md"
                           else "Text · Preview or ask about this file")
                st.code(file.read_text(encoding="utf-8"), language=None, wrap_lines=True)
                if st.checkbox("Ask about this file only", key=f"scope-{workspace.id}"):
                    source = selected
        if selected and local_edit_enabled():
            render_editor(workspace, selected, generator if provider == "local" else None)
            st.download_button("Download project ZIP", workspace.archive(), "project.zip")
        if st.session_state.index is None and st.button("Rebuild index"):
            try:
                st.session_state.index, st.session_state.chunk_count = create_index(workspace)
                st.rerun()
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
                    text, sources, hits = answer_question(question, generator, provider=provider, source=source)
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
