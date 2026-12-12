from pathlib import Path
from chunking import chunk_text

SUPPORTED_EXTENSIONS = ['.md','.txt']

def load_chunks(folder: Path, max_words: int, overlap_words: int)->list[dict]:
    files = [entry for entry in folder.rglob('*') if entry.is_file() and entry.suffix.lower() in SUPPORTED_EXTENSIONS]
    res = []
    for file in sorted(files):
        content = file.read_text(encoding='utf-8')
        chunks = chunk_text(content,max_words=max_words, overlap_words=overlap_words)
        for i,chunk in enumerate(chunks):
            res.append({
                'text': chunk,
                'source': file.relative_to(folder).as_posix(),
                'chunk_index': i
            })
    return res
        
        
