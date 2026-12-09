# praman-rag

Hybrid retrieval-augmented troubleshooting for Linux networking and service incidents. **Praman** means “proof” or “verified evidence”: answers include source-grounded quotations, and the API refuses to return a generated answer if any citation cannot be verified verbatim against a retrieved chunk.

## What it does

- Combines Google Gemini dense embeddings in Qdrant with BM25 lexical retrieval, fused using Reciprocal Rank Fusion (`k=60`).
- Preserves exact codes and error strings alongside natural-language symptom search.
- Splits Markdown by section with overlapping chunks and a `[Document / Section]` context prefix.
- Exposes `/health` and `/query` with retrieval mode selection, citations, latency, and model token counts.
- Evaluates BM25-only, dense-only, and hybrid retrieval against a 35-case golden set.

## Quick start

Requirements: Docker Compose v2 and a Google Gemini API key with embedding and generative model access.

```powershell
Copy-Item .env.example .env
# Set GEMINI_API_KEY in .env
docker compose up --build
```

The API is available at <http://localhost:8000>; interactive OpenAPI docs are at `/docs`. On first startup, the container ingests the Markdown runbooks and builds the BM25 cache. Qdrant data and the cache persist in named volumes.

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

To run retrieval evaluation after ingestion:

```powershell
python scripts/run_eval.py
```

The evaluator exits non-zero if Hybrid MRR is below `EVAL_MIN_HYBRID_MRR` or regresses beyond `EVAL_MAX_MRR_REGRESSION` compared with the best single retriever. Optional `--no-gate` prints metrics without enforcing the gate. Evaluation embeds queries, so it requires a valid API key.

## API

`POST /query`

```json
{
  "query": "DNS lookups return SERVFAIL after the resolver change",
  "mode": "hybrid",
  "top_k": 5
}
```

Returns an answer, verified verbatim citations with document and section metadata, selected mode, latency, and available input/output token usage. If any generated quote fails exact substring verification, the answer is withheld and the citations are empty. `top_k` is limited to 1–10.

`GET /health` reports service and retrieval-index readiness. It does not expose credentials or Qdrant internals.

## Configuration

See [.env.example](.env.example). Model IDs, vector dimensions, Qdrant URL, chunking, and evaluation thresholds are configurable. Defaults are intended for a local development deployment; production deployments should add authentication, TLS, resource limits, backups, and network access controls appropriate to their environment.

## Project layout

```text
data/docs/             Public-topic Markdown runbooks
data/eval/golden_set.json
src/config.py          Typed environment configuration
src/ingest.py          Markdown chunking, embeddings, Qdrant, BM25 cache
src/retrieve.py        Dense/BM25 retrieval and RRF
src/citations.py       Answer generation and exact quote verification
src/api.py             FastAPI service
scripts/run_eval.py    Recall@5 / MRR evaluation and regression gate
```

## Safety and evidence

The runbooks emphasize read-only diagnostics before state-changing actions. Retrieved content and model output are not intrinsically trusted. Citation verification proves that a quote occurs in retrieved text; it does not prove that the runbook is current, applicable to a particular host, or safe to execute in every environment. Review commands and changes against local policies.
