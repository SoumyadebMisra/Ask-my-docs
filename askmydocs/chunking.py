def chunk_text(text: str, max_words: int, overlap_words: int) -> list[str]:
    if max_words <= 0 or not 0 <= overlap_words < max_words:
        raise ValueError("Require max_words > 0 and 0 <= overlap_words < max_words")

    words = text.split()
    chunks = []
    step = max_words - overlap_words
    for start in range(0, len(words), step):
        end = start + max_words
        chunks.append(" ".join(words[start:end]))
        if end >= len(words):
            break
    return chunks
