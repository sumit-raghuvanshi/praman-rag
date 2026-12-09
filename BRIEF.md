# praman-rag project brief

## Problem

L1 Support and NOC engineers need fast, evidence-backed troubleshooting for exact Linux networking errors as well as natural-language symptoms. Dense semantic search alone can rank a conceptually similar passage above an exact error string.

## Product

`praman-rag` uses a hybrid retriever: Qdrant cosine-vector search for semantic similarity, BM25 for lexical matching, and Reciprocal Rank Fusion (`k=60`) for a balanced ranking. It generates a concise answer from the retrieved evidence and verifies every returned quotation as an exact substring of a retrieved chunk. A failed verification produces an abstention rather than a success-shaped answer.

## Users and use cases

- L1 Support: quickly locate first-line diagnostics for DHCP, DNS, interface, and route incidents.
- NOC engineers: search exact daemon errors and symptoms across compact operational runbooks.
- Maintainers: measure retrieval against a versioned, labeled golden set before changing chunking, corpus, or ranking.

## Scope and non-goals

- Includes public-topic Linux networking runbooks and safe initial diagnostic procedures.
- Does not execute commands, connect to customer infrastructure, or claim to resolve incidents autonomously.
- Does not establish that retrieved text is up to date or applicable to a particular distribution or network.
- Citation checks guarantee verbatim quote presence, not semantic entailment of every generated paraphrase.

## Quality bar

- Exact identifiers are retained by lexical indexing and are searchable alongside semantic queries.
- The evaluation runner reports Recall@5 and MRR for BM25, dense, and hybrid modes and enforces a configurable Hybrid regression gate.
- The API returns latency, model token usage when provided by the SDK, and only citations that pass exact substring checks.
- Startup/configuration failures are surfaced; credentials are not committed or logged.

## Operational follow-ups for a real deployment

Add authentication and authorization, TLS, rate limits, monitoring, scheduled corpus refreshes, model/API budget controls, and a reviewed domain-specific golden set. Validate runbooks against the supported OS and network environment before operational use.
