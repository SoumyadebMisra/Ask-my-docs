import math
import bisect

def cosine_similarity(a: list, b: list)-> float:
    if len(a) != len(b):
        raise ValueError('Dimensions differ!')
    dot_prod = 0
    for i in range(len(a)):
        dot_prod += a[i]*b[i]

    sq_a = [x*x for x in a]
    sq_b = [y*y for y in b]
    la = 0
    for x in sq_a:
        la += x
    la = math.sqrt(la)
    lb = 0
    for y in sq_b:
        lb += y
    lb = math.sqrt(lb)
    if la == 0 or lb == 0:
        raise ValueError('Invalid vector length!')
    res = float(dot_prod/(la*lb))
    return res


def rank_chunks(query_vector: list[float],chunks: list[dict], chunk_vectors: list[list[float]], k:int)-> list[dict]:
    chunk_scores = []
    res = []
    for idx in range(len(chunks)):
        chunk = chunks[idx]
        chunk_vec = chunk_vectors[idx]
        cosine_score = cosine_similarity(query_vector, chunk_vec)
        if not res:
            res.append({
                **chunk,
                'score': cosine_score
            })
            chunk_scores.append(cosine_score)
        else:
            pos = bisect.bisect_left(chunk_scores,cosine_score)
            if pos >= len(chunk_scores):
                res.append({
                    **chunk,
                    'score': cosine_score
                })
                chunk_scores.append(cosine_score)
            else:
                chunk_scores.insert(pos,cosine_score)
                res.insert(pos,{
                    **chunk,
                    'score': cosine_score
                })
    res = res[::-1]
    return res[:k]