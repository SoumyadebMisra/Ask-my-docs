def chunk_text(text: str, max_words: int, overlap_words: int) -> list[str]:
    if not text:
        return []
    if max_words < 0 or max_words < overlap_words or overlap_words < 0:
        raise ValueError('Invalid max_words and overlap_words!')
    words = text.split()
    chunk_lst = []
    print(words)
    total_words = len(words)
    if total_words <= max_words:
        return [text]
    if max_words <= overlap_words:
        raise ValueError('max_words is less than overlap_words!')
    diff = (max_words - overlap_words)
    for chunk_beg_idx in range(0,total_words,diff):
        tmp = chunk_beg_idx
        chunk = ''
        while tmp < chunk_beg_idx + max_words and tmp < total_words:
            chunk += words[tmp]
            chunk += ' '
            tmp+=1
        chunk = chunk.strip()
        print("Chunk : ",chunk)
        chunk_lst.append(chunk)
        if tmp == total_words:
            break
        print(chunk_beg_idx)
    return chunk_lst
