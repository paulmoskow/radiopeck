"""BM25 keyword search and hybrid (BM25 + embeddings) search over the station documents.

BM25 is the classic ranking function of text search engines: a station scores higher when it
contains the query words, rare words count more than common ones ("record" matters more than
"radio"), and a short text counts more than a long one.

Hybrid search takes the top of two rankings (embeddings and BM25) and merges them with
Reciprocal Rank Fusion: every station gets 1 / (60 + rank) from each ranking that contains it,
and the scores are added. A station that both systems like wins; one that only one system
likes still has a chance.

Needs:  pip install rank-bm25
Usage:  python pipeline/hybrid_search.py "Radio Record"
"""

import re
import sys
from collections import defaultdict

import numpy as np
from rank_bm25 import BM25Okapi

from search_embeddings import search as embedding_search

DEPTH = 100  # how many stations each system hands to the merge
RRF_K = 60   # the usual constant; it softens the difference between rank 1 and rank 5


def tokenize(text):
    """Lower-case words. Chinese and Japanese have no spaces, so every such character is a token."""
    return re.findall(r"[぀-ヿ㐀-鿿]|\w+", text.lower())


class Bm25Index:
    def __init__(self, ids, texts):
        self.ids = ids
        self.bm25 = BM25Okapi([tokenize(texts[station_id]) for station_id in ids])

    def search(self, query, top_k):
        scores = self.bm25.get_scores(tokenize(query))
        best = np.argsort(scores)[::-1][:top_k]
        return [self.ids[i] for i in best if scores[i] > 0]  # a score of 0 means "no query word found"


def reciprocal_rank_fusion(rankings, top_k, k=RRF_K):
    fused = defaultdict(float)
    for ranking in rankings:
        for rank, station_id in enumerate(ranking, start=1):
            fused[station_id] += 1 / (k + rank)
    return sorted(fused, key=fused.get, reverse=True)[:top_k]


def hybrid_search(query, model, matrix, ids, bm25_index, top_k=10):
    by_embedding = [station_id for station_id, _ in embedding_search(query, model, matrix, ids, top_k=DEPTH)]
    by_bm25 = bm25_index.search(query, DEPTH)
    return reciprocal_rank_fusion([by_embedding, by_bm25], top_k)


def main():
    from sentence_transformers import SentenceTransformer

    from search_embeddings import MODEL, load_data

    sys.stdout.reconfigure(encoding="utf-8")
    matrix, ids, texts = load_data()
    model = SentenceTransformer(MODEL)
    bm25_index = Bm25Index(ids, texts)

    queries = [" ".join(sys.argv[1:])] if len(sys.argv) > 1 else iter(lambda: input("> ").strip(), "")
    for query in queries:
        print(f"\nQuery: {query}")
        for rank, station_id in enumerate(hybrid_search(query, model, matrix, ids, bm25_index), start=1):
            print(f"{rank:2}. {texts[station_id]}")
        print()


if __name__ == "__main__":
    main()
