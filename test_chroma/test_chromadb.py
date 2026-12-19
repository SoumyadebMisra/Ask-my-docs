import chromadb
from sentence_transformers import SentenceTransformer
from askmydocs.ingestion import load_chunks
from pathlib import Path

model = SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')

client = chromadb.PersistentClient(path='.chroma-playground')

collection = client.get_or_create_collection(
    name='practice',
    embedding_function=None
)
folder = Path('company-doc')
chunks = load_chunks(folder=folder, max_words=8, overlap_words=0)
chunk = next(c for c in chunks if c['source'] == 'policies/returns.md')
embedding = model.encode([chunk['text']])[0]
print('Chunk : ',chunk)
id = f'{chunk['source']}#{chunk['chunk_index']}'
collection.upsert(ids=[id],embeddings=[embedding],documents=[chunk['text']],metadatas=[{
    'source': chunk['source'],
    'chunk_index': chunk['chunk_index']
}])
print('Count of records: ', collection.count())
print('Record: ', collection.get(ids=[id]))
