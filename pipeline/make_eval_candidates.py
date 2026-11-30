"""Build the candidate table for hand-labelling the search evaluation set.

For every query in data/eval/queries.txt, two systems each propose their top stations:
  * embeddings (semantic search)
  * a deliberately simple keyword baseline
The union is shuffled and written to data/eval/candidates.csv with an empty `relevant` column.
You fill it with 1 (a good answer to the query) or 0.
Which system found which station goes to a separate file, so it cannot bias the labelling.
"""

import csv
import json
import random
import re
from pathlib import Path

from sentence_transformers import SentenceTransformer

from search_embeddings import MODEL, load_data, search

ROOT = Path(__file__).resolve().parent.parent
EVAL_DIR = ROOT / "data" / "eval"
PER_SYSTEM = 15
STOP_WORDS = {"the", "and", "for", "from", "with", "without"}


def read_queries():
    queries = []
    for line in (EVAL_DIR / "queries.txt").read_text(encoding="utf-8").splitlines():
        query = line.strip()
        if query and query not in queries:
            queries.append(query)
    return queries


def keyword_search(query, texts, top_k):
    """Naive baseline: stations whose text contains the most words of the query."""
    words = [w for w in re.findall(r"\w+", query.lower()) if len(w) >= 3 and w not in STOP_WORDS]
    scored = []
    for station_id, text in texts.items():
        lowered = text.lower()
        hits = sum(1 for w in words if w in lowered)
        if hits > 0:
            scored.append((hits, -len(text), station_id))  # more hits first, then shorter text
    scored.sort(reverse=True)
    return [station_id for _, _, station_id in scored[:top_k]]


def main():
    out_csv = EVAL_DIR / "candidates.csv"
    if out_csv.exists():
        # Hours of labelling must never be overwritten by accident.
        raise SystemExit(f"{out_csv} already exists. Move or delete it first if you really want a new one.")

    queries = read_queries()
    print(f"{len(queries)} queries")
    matrix, ids, texts = load_data()
    model = SentenceTransformer(MODEL)
    rng = random.Random(42)  # a fixed seed: the shuffle is the same on every run

    rows = []
    sources = {}
    for query in queries:
        by_embedding = [sid for sid, _ in search(query, model, matrix, ids, top_k=PER_SYSTEM)]
        by_keyword = keyword_search(query, texts, PER_SYSTEM)

        pool = list(dict.fromkeys(by_embedding + by_keyword))  # union without duplicates, order kept
        rng.shuffle(pool)  # so the position in the table does not hint at the rank

        for station_id in pool:
            rows.append({"query": query, "id": station_id, "text": texts[station_id], "relevant": ""})
            found_by = []
            if station_id in by_embedding:
                found_by.append("embedding")
            if station_id in by_keyword:
                found_by.append("keyword")
            sources[f"{query}|{station_id}"] = found_by

    # utf-8-sig: Excel then shows Cyrillic and Chinese correctly.
    with open(out_csv, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["query", "id", "text", "relevant"])
        writer.writeheader()
        writer.writerows(rows)
    (EVAL_DIR / "candidate_sources.json").write_text(
        json.dumps(sources, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(f"{len(rows)} rows written to {out_csv}")


if __name__ == "__main__":
    main()