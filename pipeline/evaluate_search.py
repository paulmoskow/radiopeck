"""Compare search systems on the hand-labelled evaluation set.

Systems: semantic search (embeddings) and the naive keyword baseline.
Metrics, per query and then averaged over queries:
  P@10     share of the top 10 that are relevant
  nDCG@10  like P@10, but a relevant station counts more the higher it is ranked (1.0 = ideal order)
  RR       reciprocal rank: 1 / rank of the first relevant station (0 if none in the top 10)
Queries without any relevant station are skipped: nothing can be measured on them.

Stations that are not in candidates.csv were never labelled and count as not relevant.
The top 10 of both systems always lie inside that file, because it was built from their top 15.
"""

import csv
import math
import sys
from collections import defaultdict
from pathlib import Path

from sentence_transformers import SentenceTransformer

from make_eval_candidates import keyword_search
from search_embeddings import MODEL, load_data, search

EVAL_DIR = Path(__file__).resolve().parent.parent / "data" / "eval"
K = 10


def load_labels():
    queries = []
    relevant = defaultdict(set)
    with open(EVAL_DIR / "candidates.csv", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            query = row["query"]
            if query not in queries:
                queries.append(query)
            if row["relevant"].strip() == "1":
                relevant[query].add(row["id"])
    return queries, relevant


def precision_at_k(ranked, relevant):
    return sum(1 for station_id in ranked[:K] if station_id in relevant) / K


def ndcg_at_k(ranked, relevant):
    # rank 1 weighs 1/log2(2) = 1, rank 2 weighs 1/log2(3), ... so higher ranks count more
    dcg = sum(1 / math.log2(i + 2) for i, station_id in enumerate(ranked[:K]) if station_id in relevant)
    ideal = sum(1 / math.log2(i + 2) for i in range(min(len(relevant), K)))
    return dcg / ideal


def reciprocal_rank(ranked, relevant):
    for i, station_id in enumerate(ranked[:K]):
        if station_id in relevant:
            return 1 / (i + 1)
    return 0.0


def scores(ranked, relevant):
    return (
        precision_at_k(ranked, relevant),
        ndcg_at_k(ranked, relevant),
        reciprocal_rank(ranked, relevant),
    )


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    queries, relevant = load_labels()
    matrix, ids, texts = load_data()
    model = SentenceTransformer(MODEL)

    results = []  # one row per query: (query, n_relevant, embedding scores, keyword scores)
    skipped = []
    for query in queries:
        if not relevant[query]:
            skipped.append(query)
            continue
        by_embedding = [sid for sid, _ in search(query, model, matrix, ids, top_k=K)]
        by_keyword = keyword_search(query, texts, K)
        results.append(
            (query, len(relevant[query]), scores(by_embedding, relevant[query]), scores(by_keyword, relevant[query]))
        )

    print(f"{'query':36} {'R':>3} | {'P@10 emb kw':>12} | {'nDCG emb kw':>12} | {'RR emb kw':>10}")
    for query, n_rel, emb, kw in results:
        print(
            f"{query[:36]:36} {n_rel:3} | {emb[0]:5.2f} {kw[0]:5.2f} | "
            f"{emb[1]:5.2f} {kw[1]:5.2f} | {emb[2]:4.2f} {kw[2]:4.2f}"
        )

    count = len(results)
    print(f"\nAverage over {count} queries:")
    for i, name in enumerate(["P@10", "nDCG@10", "MRR"]):
        emb_mean = sum(r[2][i] for r in results) / count
        kw_mean = sum(r[3][i] for r in results) / count
        print(f"  {name:8} embeddings {emb_mean:.3f}   keyword {kw_mean:.3f}")

    if skipped:
        print(f"\nSkipped (no relevant station labelled): {', '.join(skipped)}")

    with open(EVAL_DIR / "results.csv", "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["query", "relevant", "emb_p10", "kw_p10", "emb_ndcg10", "kw_ndcg10", "emb_rr", "kw_rr"])
        for query, n_rel, emb, kw in results:
            writer.writerow([query, n_rel, *[round(x, 3) for x in (emb[0], kw[0], emb[1], kw[1], emb[2], kw[2])]])


if __name__ == "__main__":
    main()