import chromadb
from pathlib import Path
from askmydocs.chunking import chunk_text
from askmydocs.ingestion import load_chunks

def create_collection(client, name: str) -> chromadb.Collection:
    return client.get_or_create_collection(
        name=name,
        embedding_function=None,
        configuration={"hnsw": {"space": "cosine"}},
    )


def open_collection(db_path: Path, *, create: bool = False) -> chromadb.Collection:
    client = chromadb.PersistentClient(path=str(db_path))
    if create:
        return create_collection(client, "ask-my-docs")
    return client.get_collection(name="ask-my-docs", embedding_function=None)


def index_folder(
    folder: Path, collection: chromadb.Collection, model, *,
    max_words: int = 8, overlap_words: int = 0, max_chunks: int | None = None,
) -> int:
    chunks = load_chunks(folder, max_words=max_words, overlap_words=overlap_words)
    return index_chunks(collection, model, chunks, max_chunks=max_chunks)


def index_chunks(collection, model, chunks: list[dict], *, max_chunks: int | None = None) -> int:
    if max_chunks is not None and len(chunks) > max_chunks:
        raise ValueError(f"Upload a smaller folder. The index supports up to {max_chunks:,} passages.")
    if not chunks:
        return 0
    documents = [c['text'] for c in chunks]
    ids = [f'{c['source']}#{c['chunk_index']}' for c in chunks]
    embeddings = model.encode(documents)
    metadatas = [{
        'source': chunk['source'],
        'chunk_index': chunk['chunk_index'],
        **{key: chunk[key] for key in ('start_line', 'end_line') if key in chunk},
    } for chunk in chunks]
    collection.upsert(ids=ids, 
                      embeddings=embeddings, 
                      documents=documents, 
                      metadatas=metadatas)
    return len(chunks)

def replace_source(collection, model, source: str, text: str) -> int:
    """Upsert the revised source and remove any former trailing chunks."""
    old_ids = collection.get(where={"source": source}, include=[])["ids"]
    documents = chunk_text(text, 100, 20)
    if collection.count() - len(old_ids) + len(documents) > 2_000:
        raise ValueError("This edit would exceed the 2,000 passage limit.")
    ids = [f"{source}#{index}" for index in range(len(documents))]
    if documents:
        collection.upsert(
            ids=ids,
            documents=documents,
            embeddings=model.encode(documents),
            metadatas=[{"source": source, "chunk_index": i} for i in range(len(documents))],
        )
    stale = set(old_ids).difference(ids)
    if stale:
        collection.delete(ids=sorted(stale))
    return collection.count()


def search(question: str, collection: chromadb.Collection, model, *, k: int = 3, source: str | None = None) -> list[dict]:
    if k < 1:
        raise ValueError("k must be at least 1")
    question = question.strip()
    if not question:
        raise ValueError("Question must not be blank")

    count = collection.count()
    if count == 0:
        return []

    ques_em = model.encode([question])
    res = collection.query(
        query_embeddings=ques_em,
        include=["documents", "metadatas", "distances"],
        n_results=min(k, count),
        where={"source": source} if source is not None else None,
    )
    compiled_chunks = [
        {
            "id": doc_id,
            "text": text,
            "score": 1 - dist,
            **metadata,
        }
        for doc_id, text, metadata, dist in zip(
            res["ids"][0],
            res["documents"][0],
            res["metadatas"][0],
            res["distances"][0],
        )
    ]
    return compiled_chunks
