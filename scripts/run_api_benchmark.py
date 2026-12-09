import argparse
import json
import math
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.build_golden_set import load_golden_set
from src.config import get_settings

SAMPLE_CASE_IDS = (
    "exact-rtnetlink",
    "exact-dhcp-nak",
    "exact-servfail",
    "symptom-interface-down",
    "mixed-route-duplicate",
    "mixed-servfail",
    "symptom-no-lease",
    "symptom-default-gateway",
    "symptom-loopback",
    "symptom-application-layer",
)


def percentile_nearest_rank(values: list[float], percentile: float) -> float:
    if not values:
        raise ValueError("Cannot calculate a percentile from an empty sample")
    ordered = sorted(values)
    rank = max(1, math.ceil(percentile * len(ordered)))
    return ordered[rank - 1]


def query_api(base_url: str, query: str, timeout: float) -> tuple[dict, float]:
    request = Request(
        f"{base_url.rstrip('/')}/query",
        data=json.dumps({"query": query, "mode": "hybrid", "top_k": 5}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    started = time.perf_counter()
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read())
    except (HTTPError, URLError, TimeoutError) as exc:
        raise RuntimeError(f"Query request failed: {exc}") from exc
    return payload, (time.perf_counter() - started) * 1000


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure latency and token usage from real /query calls.")
    parser.add_argument("--url", default="http://localhost:8000", help="Base URL of the running Praman API.")
    parser.add_argument("--timeout", type=float, default=120, help="Per-request timeout in seconds.")
    parser.add_argument(
        "--output",
        type=Path,
        help="Optional path to save the JSON report.",
    )
    args = parser.parse_args()

    golden_by_id = {case.id: case for case in load_golden_set()}
    missing = [case_id for case_id in SAMPLE_CASE_IDS if case_id not in golden_by_id]
    if missing:
        raise ValueError(f"API benchmark sample cases missing from golden set: {', '.join(missing)}")

    requests = []
    for case_id in SAMPLE_CASE_IDS:
        case = golden_by_id[case_id]
        payload, wall_ms = query_api(args.url, case.query, args.timeout)
        usage = payload.get("token_usage") or {}
        requests.append(
            {
                "id": case.id,
                "query": case.query,
                "http_wall_ms": round(wall_ms, 2),
                "api_latency_ms": payload["latency_ms"],
                "input_tokens": usage.get("input_tokens"),
                "output_tokens": usage.get("output_tokens"),
                "citations_verified": payload["citations_verified"],
            }
        )

    reported_input_tokens = [item["input_tokens"] for item in requests if item["input_tokens"] is not None]
    reported_output_tokens = [item["output_tokens"] for item in requests if item["output_tokens"] is not None]
    if len(reported_input_tokens) != len(requests) or len(reported_output_tokens) != len(requests):
        raise RuntimeError("API did not report token counts for every benchmark request")

    report = {
        "measured_at_utc": datetime.now(timezone.utc).isoformat(),
        "api_url": args.url.rstrip("/"),
        "mode": "hybrid",
        "chat_model": get_settings().chat_model,
        "embedding_model": get_settings().embedding_model,
        "sample_count": len(requests),
        "percentile_method": "nearest-rank (p50 uses median)",
        "latency_ms": {
            "api_p50": round(statistics.median(item["api_latency_ms"] for item in requests), 2),
            "api_p95": round(percentile_nearest_rank([item["api_latency_ms"] for item in requests], 0.95), 2),
            "http_wall_p50": round(statistics.median(item["http_wall_ms"] for item in requests), 2),
            "http_wall_p95": round(percentile_nearest_rank([item["http_wall_ms"] for item in requests], 0.95), 2),
        },
        "average_token_usage": {
            "input_tokens": round(statistics.mean(reported_input_tokens), 2),
            "output_tokens": round(statistics.mean(reported_output_tokens), 2),
        },
        "requests": requests,
    }
    output = json.dumps(report, indent=2)
    print(output)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output + "\n", encoding="utf-8")
        print(f"Report saved to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
