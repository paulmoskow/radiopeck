"""Compute multilingual-e5 embeddings for every station document.

Input : data/embeddings/documents.jsonl  (one JSON object per line: station id + text)
Output: data/embeddings/embeddings.npy       float32 matrix, one normalised row per station
        data/embeddings/embedding_ids.json   station ids, in the same order as the rows

The model needs the prefix "passage: " on documents and "query: " on search queries.
Vectors are normalised, so a dot product between two of them is their cosine similarity.
"""

import argparse
import json
import time
from pathlib import Path

import numpy as np
from sentence_transformers import SentenceTransformer

MODEL = "intfloat/multilingual-e5-small"
ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "embeddings"

TEXT_KEYS = ("text", "document", "doc")
ID_KEYS = ("stationuuid", "id", "uuid")


def pick(record: dict, keys: tuple, what: str) -> str:
    for key in keys:
        if key in record:
            return key
    raise SystemExit(f"No {what} field in documents.jsonl. Fields found: {sorted(record)}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--docs", type=Path, default=OUT_DIR / "documents.jsonl")
    parser.add_argument("--limit", type=int, default=0, help="embed only the first N documents (a quick trial run)")
    parser.add_argument("--batch-size", type=int, default=64)
    args = parser.parse_args()

    with open(args.docs, encoding="utf-8") as f:
        records = [json.loads(line) for line in f if line.strip()]
    if args.limit:
        records = records[: args.limit]

    text_key = pick(records[0], TEXT_KEYS, "text")
    id_key = pick(records[0], ID_KEYS, "station id")

    texts = [r[text_key] for r in records]
    texts = [t if t.startswith("passage: ") else "passage: " + t for t in texts]
    ids = [r[id_key] for r in records]

    print(f"{len(texts)} documents; fields used: text='{text_key}', id='{id_key}'")
    print(f"Loading {MODEL} (the first run downloads about 0.5 GB)...")
    model = SentenceTransformer(MODEL)

    started = time.time()
    vectors = model.encode(
        texts,
        batch_size=args.batch_size,
        normalize_embeddings=True,
        show_progress_bar=True,
        convert_to_numpy=True,
    ).astype(np.float32)
    seconds = time.time() - started

    # A trial run must not overwrite the real files.
    suffix = "_sample" if args.limit else ""
    np.save(OUT_DIR / f"embeddings{suffix}.npy", vectors)
    (OUT_DIR / f"embedding_ids{suffix}.json").write_text(json.dumps(ids), encoding="utf-8")

    print(f"Done: matrix {vectors.shape}, {vectors.dtype}, {seconds / 60:.1f} min")
    print(f"First vector length (should be 1.0): {float(np.linalg.norm(vectors[0])):.3f}")


if __name__ == "__main__":
    main()