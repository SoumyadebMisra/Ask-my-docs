import chromadb
from sentence_transformers import SentenceTransformer

query = 'How long do I have to send back an overseas order?'
model = SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')
q_em = model.encode([query])[0]

client = chromadb.PersistentClient(path='.chroma-playground')
collection = client.get_or_create_collection(name='practice', embedding_function=None)
res = collection.query(query_embeddings=[q_em], n_results=2)
print('Query result: ', res)