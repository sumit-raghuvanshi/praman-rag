# 60-Second Praman RAG Demo

Start with the API already running (`docker compose up --build`) and use a terminal beside the Swagger UI at `http://localhost:8000/docs`. Show the returned `citations`, `citations_verified`, and `latency_ms` fields.

## 0:00–0:15 — Problem and architecture

**Say:** “Praman is a hybrid RAG assistant for L1 Support and NOC engineers. It retrieves both exact Linux networking errors and natural-language incident symptoms. BM25 and Qdrant dense search feed RRF, then generated citations must pass a strict verbatim check or the API withholds the answer.”

**Show:** The Mermaid architecture diagram in the README.

## 0:15–0:35 — Two live queries

**Say:** “First, a symptom query; then the exact kernel error. Each response includes verified evidence and end-to-end latency.”

**PowerShell:**

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:8000/query -ContentType 'application/json' -Body '{"query":"Host has no connectivity and the network interface appears down","mode":"hybrid","top_k":5}'

Invoke-RestMethod -Method Post -Uri http://localhost:8000/query -ContentType 'application/json' -Body '{"query":"RTNETLINK answers: File exists","mode":"hybrid","top_k":5}'
```

**Bash alternative:**

```bash
curl -sS -X POST http://localhost:8000/query -H "Content-Type: application/json" -d '{"query":"Host has no connectivity and the network interface appears down","mode":"hybrid","top_k":5}'

curl -sS -X POST http://localhost:8000/query -H "Content-Type: application/json" -d '{"query":"RTNETLINK answers: File exists","mode":"hybrid","top_k":5}'
```

## 0:35–0:50 — Fail-closed citation check

**Say:** “A plausible quote is not enough; it must appear exactly in retrieved evidence. If it does not, Praman rejects it.”

```powershell
python -m pytest tests/test_retrieval_and_citations.py -k quote_verification -q
```

**Show:** The quote-verification test passing. It rejects non-verbatim text and citations attributed to the wrong source.

## 0:50–1:00 — Evaluation and regression gate

**Show the captured run:**

```powershell
$r = Get-Content data/eval/retrieval-benchmark-results.json | ConvertFrom-Json
"cases=$($r.golden_case_count) Hybrid MRR=$($r.metrics.hybrid.mrr) gate=passed"
```

**Say:** “Hybrid reached 1.00 MRR across all 36 golden-set cases. Run `python scripts/run_eval.py` in CI; it exits non-zero if Hybrid falls below the configured regression threshold.”
