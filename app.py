from functools import partial
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from weakref import finalize

import chromadb
import requests
import streamlit as st
from sentence_transformers import SentenceTransformer
from httpx import TransportError
from ollama import ResponseError

from answering import answer_from_hits, cited_answer
from generation import generate_answer, model_choices, setting
from uploads import save_documents, zipped_documents
from vector_store import create_collection, index_folder, search

DEMO_FOLDER = Path(__file__).with_name("company-doc")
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


def build_index(folder: Path):
    index = DocumentIndex(chroma_client())
    try:
        count = index_folder(
            folder, index.collection, embedding_model(),
            max_words=100, overlap_words=20, max_chunks=2_000,
        )
        if not count:
            raise ValueError("No readable Markdown or text was found in that folder.")
    except Exception:
        index.close()
        raise
    old_index = st.session_state.index
    st.session_state.update(index=index, chunk_count=count, messages=[])
    if old_index is not None:
        old_index.close()


def answer_question(question: str, generator, *, cloud: bool):
    hits = search(question, st.session_state.index.collection, embedding_model())
    if generator is None:
        return "Here are the closest passages from your documents.", [], hits

    try:
        answer, lookup = answer_from_hits(question, hits, generator)
    except ResponseError as error:
        if error.status_code != 402:
            raise
        LOGGER.warning("Ollama Cloud requires plan access or usage credits (status=402)")
        return "Hosted answers are unavailable. Expand Retrieved passages to see the closest matches.", [], hits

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


st.set_page_config(page_title="Ask My Docs", page_icon="📚", layout="centered")
st.title("Ask My Docs")
st.caption("Upload Markdown and text files, then ask questions about what they say.")

if "index" not in st.session_state:
    st.session_state.update(index=None, chunk_count=0, messages=[], upload_version=0)

cloud = setting("ASK_DOCS_BACKEND", "local") == "cloud"
api_key = setting("OLLAMA_API_KEY").strip()
answer_enabled = not cloud or bool(api_key)
models = model_choices(cloud=cloud)

with st.sidebar:
    answer_model = st.selectbox(
        "Answer model",
        models,
        key="cloud_answer_model" if cloud else "local_answer_model",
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
    if st.session_state.index is not None and st.button("Clear documents"):
        st.session_state.index.close()
        st.session_state.update(
            index=None, chunk_count=0, messages=[], upload_version=version + 1
        )
        st.rerun()

generator = (
    partial(generate_answer, model=answer_model, cloud=cloud, api_key=api_key)
    if answer_enabled and answer_model in models else None
)

if index_clicked or demo_clicked:
    try:
        with st.spinner("Indexing documents…"):
            if demo_clicked:
                build_index(DEMO_FOLDER)
            else:
                with TemporaryDirectory() as directory:
                    folder = Path(directory)
                    documents = (
                        zipped_documents(archive.getvalue()) if archive is not None
                        else ((file.name, file.getvalue()) for file in files)
                    )
                    save_documents(documents, folder)
                    build_index(folder)
    except ValueError as error:
        st.error(str(error))
    except Exception:
        LOGGER.exception("Document indexing failed")
        st.error("Indexing failed. Check that the embedding model is available and try again.")

if st.session_state.index is None:
    st.info("Choose a folder or ZIP in the sidebar, or try the sample documents.")
else:
    st.sidebar.caption(f"{st.session_state.chunk_count} passages indexed")

if generator is None:
    st.caption("Passage search mode. The hosted answer model has not been configured.")
elif cloud:
    st.caption("The hosted answer model receives your question and the retrieved passages.")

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
                text, sources, hits = answer_question(question, generator, cloud=cloud)
        except (ResponseError, requests.HTTPError) as error:
            if isinstance(error, ResponseError):
                status = error.status_code
            else:
                status = error.response.status_code if error.response is not None else None
            LOGGER.warning("Ollama rejected the answer request (cloud=%s, status=%s)", cloud, status)
            if cloud and status in (401, 403):
                st.error("Ollama Cloud rejected access. Check the API key and model access in Streamlit secrets.")
            elif status == 404:
                st.error(f"Ollama could not find the model {answer_model}.")
            elif status == 429:
                st.error("Ollama has reached a usage limit. Try again later.")
            else:
                st.error("Ollama could not generate an answer. Try again later.")
        except (requests.RequestException, ConnectionError, TransportError, KeyError) as error:
            LOGGER.warning("Ollama answer failed (cloud=%s, error=%s)", cloud, type(error).__name__)
            if cloud:
                st.error("Could not get a response from Ollama Cloud. Try again later.")
            else:
                st.error("Could not reach local Ollama. Start it and try again.")
        else:
            render_answer(text, sources, hits)
            st.session_state.messages.append((question, text, sources, hits))
