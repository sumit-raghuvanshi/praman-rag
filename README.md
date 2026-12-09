# praman-rag

**Praman** means “proof” or “verified evidence.” `praman-rag` is built for **L1 Support and NOC engineers** who need fast, verified diagnostics during live Linux networking and service incidents. It retrieves both exact error codes—such as `DHCP-NAK-04`, `RTNETLINK answers: File exists`, and `SERVFAIL`—and natural-language symptoms. Runbook-grounded generation and fail-closed citation checks are designed to reduce invented command guidance; answers are withheld if citations cannot be verified against retrieved text.

## What it does

- Combines BM25 lexical retrieval and Google Gemini dense embeddings in Qdrant using Reciprocal Rank Fusion (`k=60`).
- Keeps error identifiers intact for exact lexical matching alongside symptom-based semantic retrieval.
- Splits public Markdown runbooks by section, with overlapping chunks prefixed `[Document / Section]`.
- Grounds generated answers in retrieved passages and verifies each citation as a verbatim substring of a retrieved chunk. Any failed quote causes a fail-closed response.
- Exposes `/health` and `/query`, including verified citations, request latency, and available model token counts.

## Architecture

```mermaid
flowchart LR
    U[User Query] --> P[Parallel Retrieval]
    P --> B[BM25 Lexical Search]
    P --> D[Qdrant Dense Search<br/>Gemini Embeddings]
    B --> R[Reciprocal Rank Fusion<br/>k=60]
    D --> R
    R --> G[Grounded LLM Generation]
    G --> V{Strict Verbatim<br/>Substring Verifier}
    V -->|All quotes verified| A[Verified API Response]
    V -->|Any quote fails| F[Fail-Closed API Response<br/>Answer withheld]
```

## Quick start

Requirements: Docker Compose v2 and a Google Gemini API key with embedding and generative model access.

```powershell
Copy-Item .env.example .env
# Set GEMINI_API_KEY in .env
docker compose up --build
```

The API is available at <http://localhost:8000>; interactive OpenAPI docs are at `/docs`. On first startup, the container embeds the Markdown runbooks and builds the BM25 cache. Runbook embeddings and query-time prompts are sent to the configured Google Gemini API; see [Safety and evidence](#safety-and-evidence). Qdrant data and the BM25 cache persist in named volumes.

Example:

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:8000/query `
  -ContentType 'application/json' `
  -Body '{"query":"RTNETLINK answers: File exists","mode":"hybrid","top_k":5}'
```

Modes are `hybrid` (default), `dense`, and `bm25`. Use `curl` or an API client instead of `Invoke-RestMethod` on other platforms. No answer is a substitute for local change control or site-specific runbooks.

## Run locally without Docker

Use Python 3.11+:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Set GEMINI_API_KEY in .env
docker compose up -d qdrant
python -m src.build_golden_set
python -m src.ingest
uvicorn src.api:app --reload
```

Run retrieval evaluation after ingestion:

```powershell
python scripts/run_eval.py --output data/eval/retrieval-benchmark-results.json
```

The regression gate fails if Hybrid MRR is below `EVAL_MIN_HYBRID_MRR` or regresses by more than `EVAL_MAX_MRR_REGRESSION` against the best single retriever. `--no-gate` reports metrics without enforcing the gate. The evaluator embeds each test query, so it requires a working API key and Qdrant collection.

To collect real `/query` latency and token usage from ten representative golden-set queries while the API is running:

```powershell
python scripts/run_api_benchmark.py --output data/eval/api-benchmark-results.json
```

The script records API-reported latency, client HTTP wall time, token usage, and citation-verification status. Benchmark output contains queries and measurements only, not credentials or generated answer text.

## Golden-set evaluation

The checked-in golden set contains **36 cases** (the current file has 36, rather than 35), labeled `exact_code`, `symptom`, or `mixed`. All cases were evaluated at cutoff 5 on 2026-12-09 with the repository's `scripts/run_eval.py`. Recall@5 is the fraction of labeled relevant runbook documents found in the top five; MRR is the mean reciprocal rank of the first relevant result.

| Retriever | Recall@5 | MRR |
|---|---:|---:|
| BM25 Only | 1.0000 | 0.9861 |
| Dense Only | 1.0000 | 0.9861 |
| Hybrid (RRF) | 1.0000 | 1.0000 |

**Observed Hybrid win:** `Host has no connectivity and the network interface appears down` ranked its first relevant runbook at reciprocal rank **1.0** with Hybrid, versus **0.5** for both BM25 and Dense. The checked-in `data/eval/retrieval-benchmark-results.json` contains the run timestamp, full-precision metrics, query-level win, and regression-gate result. On this run the gate passed (required Hybrid MRR: `0.906`).

## Design decisions and rejected options

| Decision | Choice | Rationale |
|---|---|---|
| Retrieval | BM25 + dense cosine search, fused by RRF (`k=60`) | Combines exact-string matching with symptom-level semantic recall. |
| Chunk context | Section-aware overlapping chunks with `[Document / Section]` prefix | Keeps the runbook section identifiable in retrieval and generation context. |
| Evidence integrity | Strict verbatim substring citation verification; fail closed | Prevents unverified citations from being returned as support for troubleshooting claims. |
| Dense-only retrieval | Rejected as the only retriever | Semantic similarity alone can miss exact kernel and DHCP error identifiers. |
| Unverified LLM citations | Rejected | A model can fabricate plausible-looking source references or troubleshooting flags. |
| Cross-encoder reranking | Deferred in v1 | Adds an extra model stage; keep local-deployment p95 latency low before adding reranking complexity. |

## Engineering failure and fix

An exact-error BM25 test on a tiny corpus returned no results even though a document contained `RTNETLINK answers: File exists`. With very small corpora, BM25 can assign **zero IDF** to every query term; filtering candidates only when their BM25 score was positive therefore discarded a real lexical match.

`src/retrieve.py` now selects BM25 candidates by query/document token overlap, then ranks those candidates by BM25 score. That preserves exact matches even when the score ties at zero. The regression case is covered by `test_bm25_finds_exact_error_identifier` in `tests/test_retrieval_and_citations.py`.

## Measured latency and token-cost estimate

Ten sequential hybrid `/query` calls were measured against the local Docker API using representative exact-code and symptom questions from the golden set. End-to-end API latency includes query embedding, retrieval, generation, and citation verification.

| Measurement | Result |
|---|---:|
| API latency p50 | 1,833.45 ms |
| API latency p95 | 2,605.73 ms |
| Client HTTP wall-time p50 / p95 | 1,841.62 / 2,674.03 ms |
| Average chat input / output tokens | 864 / 299.2 |
| Chat-model estimate per 1,000 queries | **about $1.01 USD** |

The cost estimate uses the observed average token usage and Gemini 3.5 Flash-Lite Standard paid-tier rates of `$0.30` per million input tokens and `$2.50` per million output tokens: `864,000 × $0.30 / 1,000,000 + 299,200 × $2.50 / 1,000,000 = $1.0072`. It estimates **generation only**; query-embedding charges, free-tier eligibility, discounts, hosting, and network costs are excluded. Rates can change; see the [official Gemini 3.5 Flash-Lite pricing](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite) and [Gemini Embedding pricing](https://ai.google.dev/gemini-api/docs/models/gemini-embedding-001).

Latency is a ten-request local sample, not a production load test or service-level guarantee. Percentiles use the nearest-rank method (p50 uses the median). The raw sample, including each request's latency, token usage, and verification outcome, is in `data/eval/api-benchmark-results.json`. Nine responses had verified citations; one was withheld by the fail-closed verifier.

## Demo

**60-second walkthrough recording:** _Coming soon — add a video link here._

Suggested walkthrough:

1. Ask a natural-language symptom, such as “Host has no connectivity and the network interface appears down.”
2. Search an exact string, such as `RTNETLINK answers: File exists`.
3. Show the fail-closed behavior with `python -m pytest tests/test_retrieval_and_citations.py -k quote_verification`, which proves a non-verbatim quote is rejected. In the recorded API sample, one answer was also withheld after citation verification failed.

## API

`POST /query`

```json
{
  "query": "DNS lookups return SERVFAIL after the resolver change",
  "mode": "hybrid",
  "top_k": 5
}
```

Returns an answer, verified verbatim citations with document and section metadata, selected mode, latency, and available token usage. If any generated quote fails exact substring verification, the answer is withheld and citations are empty. `top_k` is limited to 1–10.

`GET /health` reports service and retrieval-index readiness. It does not expose credentials or Qdrant internals.

## Configuration

See [.env.example](.env.example). `CHAT_MODEL` defaults to `gemini-3.5-flash-lite` and `EMBEDDING_MODEL` defaults to `gemini-embedding-001`; both are configurable via `.env`. Vector dimensions, Qdrant, chunking, and evaluation thresholds are configurable as well. Defaults are intended for local development; production deployments should add authentication, TLS, resource limits, backups, and network access controls appropriate to their environment.

## Project layout

```text
data/docs/             Public-topic Markdown runbooks
data/eval/             Golden set and captured benchmark reports
src/config.py          Typed environment configuration
src/ingest.py          Markdown chunking, embeddings, Qdrant, BM25 cache
src/retrieve.py        Dense/BM25 retrieval and RRF
src/citations.py       Answer generation and exact quote verification
src/api.py             FastAPI service
scripts/run_eval.py    Recall@5 / MRR evaluation and regression gate
scripts/run_api_benchmark.py
                       /query latency and token-usage sampler
```

## Safety and evidence

The runbooks emphasize read-only diagnostics before state-changing actions. Retrieved content and model output are not intrinsically trusted. Citation verification proves that a quote occurs in retrieved text; it does not prove that the runbook is current, applicable to a particular host, or safe to execute in every environment. Review commands and changes against local policies.

On initial ingestion, runbook text is sent to Google Gemini to create embeddings. Each `/query` request sends the question for embedding and sends the question plus retrieved runbook passages to the configured chat model. Do not send credentials, customer secrets, or sensitive incident data unless your organization's Google API terms and data-handling policy permit it.
