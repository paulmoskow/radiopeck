"""Semantic search over the station embeddings, from the terminal.

Usage:
    python pipeline/search_embeddings.py "calm french jazz"   # one query
    python pipeline/search_embeddings.py                      # interactive: type queries, empty line quits
"""

import json
import sys
from pathlib import Path

import numpy as np
from sentence_transformers import SentenceTransformer

MODEL = "intfloat/multilingual-e5-small"
EMB_DIR = Path(__file__).resolve().parent.parent / "data" / "embeddings"
TOP_K = 10


def load_data():
    matrix = np.load(EMB_DIR / "embeddings.npy")  # (32437, 384): one row per station
    ids = json.loads((EMB_DIR / "embedding_ids.json").read_text(encoding="utf-8"))

    # id -> readable text ("Name. Country: ... Genres: ...")
    texts = {}
    with open(EMB_DIR / "documents.jsonl", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                record = json.loads(line)
                texts[record["id"]] = record["text"]
    return matrix, ids, texts


def search(query, model, matrix, ids, top_k=TOP_K):
    query_vector = model.encode("query: " + query, normalize_embeddings=True)  # (384,)
    scores = matrix @ query_vector                                             # (32437,)
    best = np.argsort(scores)[::-1][:top_k]                                    # row numbers of the best
    return [(ids[i], float(scores[i])) for i in best]


def show(query, results, texts):
    print(f"\nQuery: {query}")
    for rank, (station_id, score) in enumerate(results, start=1):
        print(f"{rank:2}. {score:.3f}  {texts[station_id]}")
    print()


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # so Cyrillic and Chinese names do not crash the Windows console
    print("Loading data and model...")
    matrix, ids, texts = load_data()
    model = SentenceTransformer(MODEL)

    if len(sys.argv) > 1:  # a query was given on the command line
        query = " ".join(sys.argv[1:])
        show(query, search(query, model, matrix, ids), texts)
        return

    while True:  # interactive mode
        query = input("> ").strip()
        if not query:
            break
        show(query, search(query, model, matrix, ids), texts)


if __name__ == "__main__":
    main()