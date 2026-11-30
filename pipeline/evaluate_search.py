"""Compare search systems on the hand-labelled evaluation set.

Systems:
  naive   the simple keyword baseline (counts query words)
  bm25    a proper keyword ranking (BM25)
  emb     semantic search (embeddings)
  hybrid  BM25 + embeddings merged with Reciprocal Rank Fusion
Metrics, per query and then averaged over queries:
  P@10     share of the top 10 that are relevant
  nDCG@10  like P@10, but a relevant station counts more the higher it is ranked (1.0 = ideal order)
  RR       reciprocal rank: 1 / rank of the first relevant station (0 if none in the top 10)
Queries without any relevant station are skipped: nothing can be measured on them.

A station that was never labelled counts as not relevant. BM25 and the hybrid can return such
stations (the labelled pool came from naive + emb), so they are written to to_label.csv:
label them, add the rows to the end of candidates.csv and run this script again.
"""

import csv
import math
import sys
from collections import defaultdict
from pathlib import Path

from sentence_transformers import SentenceTransformer

from hybrid_search import Bm25Index, hybrid_search
from make_eval_candidates import keyword_search
from search_embeddings import MODEL, load_data, search

EVAL_DIR = Path(__file__).resolve().parent.parent / "data" / "eval"
K = 10
SYSTEMS = ["naive", "bm25", "emb", "hybrid"]
METRICS = ["P@10", "nDCG@10", "MRR"]


def load_labels():
    queries = []
    relevant = defaultdict(set)
    labelled = defaultdict(set)  # stations that have an explicit 0 or 1
    with open(EVAL_DIR / "candidates.csv", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            query = row["query"]
            if query not in queries:
                queries.append(query)
            value = row["relevant"].strip()
            if value in ("0", "1"):
                labelled[query].add(row["id"])
                if value == "1":
                    relevant[query].add(row["id"])
    return queries, relevant, labelled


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
    return (precision_at_k(ranked, relevant), ndcg_at_k(ranked, relevant), reciprocal_rank(ranked, relevant))


def write_to_label(unlabelled, texts):
    path = EVAL_DIR / "to_label.csv"
    if path.exists():
        with open(path, encoding="utf-8-sig", newline="") as f:
            if any(row["relevant"].strip() for row in csv.DictReader(f)):
                # never overwrite labelling work
                raise SystemExit(f"{path} already has labels: copy its rows to the end of candidates.csv, then delete it.")
    if not unlabelled:
        print("\nEvery station in the top 10 of every system is labelled.")
        return
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["query", "id", "text", "relevant"])
        writer.writeheader()
        for query, station_id in unlabelled:
            writer.writerow({"query": query, "id": station_id, "text": texts[station_id], "relevant": ""})
    print(f"\n{len(unlabelled)} stations in the top 10 have no label yet: see {path}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    queries, relevant, labelled = load_labels()
    matrix, ids, texts = load_data()
    model = SentenceTransformer(MODEL)
    bm25_index = Bm25Index(ids, texts)

    results = []  # (query, number of relevant stations, {system: (P@10, nDCG@10, RR)})
    skipped = []
    unlabelled = {}  # (query, station id) -> None; a dict keeps the order and drops duplicates
    unlabelled_per_system = defaultdict(int)
    for query in queries:
        if not relevant[query]:
            skipped.append(query)
            continue
        rankings = {
            "naive": keyword_search(query, texts, K),
            "bm25": bm25_index.search(query, K),
            "emb": [station_id for station_id, _ in search(query, model, matrix, ids, top_k=K)],
            "hybrid": hybrid_search(query, model, matrix, ids, bm25_index, top_k=K),
        }
        for system, ranked in rankings.items():
            for station_id in ranked:
                if station_id not in labelled[query]:
                    unlabelled[(query, station_id)] = None
                    unlabelled_per_system[system] += 1
        results.append((query, len(relevant[query]), {s: scores(r, relevant[query]) for s, r in rankings.items()}))

    print(f"{'nDCG@10':36} {'R':>3} | " + " ".join(f"{s:>6}" for s in SYSTEMS))
    for query, n_rel, by_system in results:
        print(f"{query[:36]:36} {n_rel:3} | " + " ".join(f"{by_system[s][1]:6.2f}" for s in SYSTEMS))

    count = len(results)
    print(f"\nAverage over {count} queries:")
    print(f"  {'':8} " + " ".join(f"{s:>7}" for s in SYSTEMS))
    for i, name in enumerate(METRICS):
        print(f"  {name:8} " + " ".join(f"{sum(r[2][s][i] for r in results) / count:7.3f}" for s in SYSTEMS))

    # Paired comparison by nDCG@10: on how many queries is the hybrid better or worse?
    for other in ("emb", "bm25"):
        better = sum(1 for r in results if r[2]["hybrid"][1] > r[2][other][1] + 0.005)
        worse = sum(1 for r in results if r[2]["hybrid"][1] < r[2][other][1] - 0.005)
        print(f"  hybrid vs {other}: better on {better}, worse on {worse}, the same on {count - better - worse}")

    print("\nUnlabelled stations in the top 10 (counted as not relevant): "
          + ", ".join(f"{s} {unlabelled_per_system[s]}" for s in SYSTEMS))
    if skipped:
        print(f"Skipped (no relevant station labelled): {', '.join(skipped)}")

    with open(EVAL_DIR / "results.csv", "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["query", "relevant"] + [f"{s}_{m}" for s in SYSTEMS for m in METRICS])
        for query, n_rel, by_system in results:
            writer.writerow([query, n_rel] + [round(x, 3) for s in SYSTEMS for x in by_system[s]])

    write_to_label(list(unlabelled), texts)


if __name__ == "__main__":
    main()
