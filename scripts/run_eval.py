import argparse
import json
import sys
import time
from pathlib import Path

from google import genai
from qdrant_client import QdrantClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.build_golden_set import load_golden_set
from src.config import get_settings
from src.ingest import load_bm25_cache
from src.retrieve import HybridRetriever

MODES = ("bm25", "dense", "hybrid")


def evaluate(retriever: HybridRetriever, cases, cutoff: int = 5) -> dict:
    totals = {
        mode: {"recall": 0.0, "reciprocal_rank": 0.0, "cases": 0}
        for mode in MODES
    }
    for case in cases:
        for mode in MODES:
            results = retriever.retrieve(case.query, mode=mode, limit=cutoff)
            relevant = set(case.relevant_docs)
            ranked_docs = [result.source for result in results]
            hits = set(ranked_docs) & relevant
            totals[mode]["recall"] += len(hits) / len(relevant)
            reciprocal_rank = next(
                (1.0 / rank for rank, doc in enumerate(ranked_docs, start=1) if doc in relevant),
                0.0,
            )
            totals[mode]["reciprocal_rank"] += reciprocal_rank
            totals[mode]["cases"] += 1
    return {
        mode: {
            "recall_at_5": values["recall"] / values["cases"],
            "mrr": values["reciprocal_rank"] / values["cases"],
            "cases": values["cases"],
        }
        for mode, values in totals.items()
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate runbook retrieval on the golden set.")
    parser.add_argument("--no-gate", action="store_true", help="Report metrics without regression gate.")
    args = parser.parse_args()

    settings = get_settings()
    api_key = settings.require_api_key()
    cases = load_golden_set()
    bm25, documents = load_bm25_cache(settings.bm25_cache_path)
    google_client = genai.Client(api_key=api_key)
    qdrant = QdrantClient(url=settings.qdrant_url, timeout=30)
    if not qdrant.collection_exists(settings.qdrant_collection):
        raise RuntimeError("Qdrant collection is missing; run python -m src.ingest")
    retriever = HybridRetriever(google_client, qdrant, bm25, documents, settings)
    started = time.perf_counter()
    metrics = evaluate(retriever, cases)
    print(json.dumps(metrics, indent=2))
    print(f"Evaluation completed in {time.perf_counter() - started:.1f}s")
    google_client.close()
    qdrant.close()

    if args.no_gate:
        return 0
    best_baseline = max(metrics["bm25"]["mrr"], metrics["dense"]["mrr"])
    hybrid_mrr = metrics["hybrid"]["mrr"]
    threshold = max(
        settings.eval_min_hybrid_mrr,
        best_baseline - settings.eval_max_mrr_regression,
    )
    if hybrid_mrr < threshold:
        print(
            f"Regression gate failed: Hybrid MRR {hybrid_mrr:.3f} "
            f"is below required {threshold:.3f}",
            file=sys.stderr,
        )
        return 1
    print(f"Regression gate passed (required Hybrid MRR >= {threshold:.3f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
