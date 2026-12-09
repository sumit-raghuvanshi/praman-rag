import argparse
import json
import sys
import time
from datetime import datetime, timezone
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
    hybrid_wins = []
    for case in cases:
        case_reciprocal_ranks = {}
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
            case_reciprocal_ranks[mode] = reciprocal_rank
            totals[mode]["reciprocal_rank"] += reciprocal_rank
            totals[mode]["cases"] += 1
        if (
            case_reciprocal_ranks["hybrid"] > case_reciprocal_ranks["bm25"]
            and case_reciprocal_ranks["hybrid"] > case_reciprocal_ranks["dense"]
        ):
            hybrid_wins.append(
                {
                    "id": case.id,
                    "query": case.query,
                    "reciprocal_rank": case_reciprocal_ranks,
                }
            )
    metrics = {
        mode: {
            "recall_at_5": values["recall"] / values["cases"],
            "mrr": values["reciprocal_rank"] / values["cases"],
            "cases": values["cases"],
        }
        for mode, values in totals.items()
    }
    metrics["hybrid_wins"] = hybrid_wins
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate runbook retrieval on the golden set.")
    parser.add_argument("--no-gate", action="store_true", help="Report metrics without regression gate.")
    parser.add_argument("--output", type=Path, help="Optional path to save the JSON report.")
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
    report = {
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "golden_case_count": len(cases),
        "cutoff": 5,
        "chat_model": settings.chat_model,
        "embedding_model": settings.embedding_model,
        "metrics": metrics,
        "duration_seconds": round(time.perf_counter() - started, 2),
    }
    output = json.dumps(report, indent=2)
    print(output)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output + "\n", encoding="utf-8")
        print(f"Report saved to {args.output}")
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
