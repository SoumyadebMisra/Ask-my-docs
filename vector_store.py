import chromadb
from pathlib import Path
from ingestion import load_chunks

def open_collection(db_path: Path, *, create: bool = False):
    client = chromadb.PersistentClient(path=str(db_path))
    if create:
        collection = client.get_or_create_collection(name='ask-my-docs', embedding_function=None, configuration={'hnsw':{'space':'cosine'}})
    else:
        collection = client.get_collection(name='ask-my-docs',embedding_function=None)
    return collection

def index_folder(folder: Path, collection, model)->int:
    chunks = load_chunks(folder=folder, max_words=8, overlap_words=0)
    if not chunks:
        return 0
    documents = [c['text'] for c in chunks]
    ids = [f'{c['source']}#{c['chunk_index']}' for c in chunks]
    embeddings = model.encode(documents)
    metadatas = [{
        'source': chunk['source'],
        'chunk_index': chunk['chunk_index']
    } for chunk in chunks]
    collection.upsert(ids=ids, 
                      embeddings=embeddings, 
                      documents=documents, 
                      metadatas=metadatas)
    return len(chunks)

def search(question: str, collection: chromadb.Collection, model, *, k: int = 3)-> list[dict]:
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
