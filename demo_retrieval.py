from askmydocs.retrieval import rank_chunks
from askmydocs.ingestion import load_chunks
from pathlib import Path
from sentence_transformers import SentenceTransformer

def retrieve(folder, question, model, *, max_words=8, overlap_words=0, k=2)->list[dict]:
    chunks = load_chunks(folder=folder, max_words=max_words,overlap_words=overlap_words)
    print(chunks)
    chunk_texts = [chunk['text'] for chunk in chunks]
    embeddings_text = model.encode(chunk_texts)
    embeddings_question = model.encode([question])
    embeddings_question = embeddings_question[0]
    ranks = rank_chunks(embeddings_question, chunks, embeddings_text, k)
    print(ranks)
    return ranks

# folder = Path('company-doc/')
# print(folder)
# model = SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')
# retrieve(folder,'How long do I have to send back an overseas order?',model)