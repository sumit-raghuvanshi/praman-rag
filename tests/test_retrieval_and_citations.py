from pathlib import Path

from rank_bm25 import BM25Okapi

from scripts.run_api_benchmark import percentile_nearest_rank
from scripts.run_eval import evaluate
from src.build_golden_set import GoldenCase, load_golden_set
from src.citations import GeneratedAnswer, GeneratedCitation, verify_citations
from src.ingest import Chunk, chunk_markdown, tokenize
from src.retrieve import HybridRetriever, RetrievedChunk


def test_tokenizer_preserves_network_error_identifiers():
    tokens = tokenize("DHCP-NAK-04 RTNETLINK answers: File exists SERVFAIL")
    assert "dhcp-nak-04" in tokens
    assert "rtnetlink" in tokens
    assert "servfail" in tokens


def test_bm25_finds_exact_error_identifier():
    documents = [
        {"text": "DHCP NAK means the server rejected the requested address.", "source": "dhcp.md", "title": "DHCP", "section": "NAK", "chunk_id": "dhcp"},
        {"text": "RTNETLINK answers: File exists when a route conflicts.", "source": "routes.md", "title": "Routes", "section": "Errors", "chunk_id": "route"},
    ]
    retriever = object.__new__(HybridRetriever)
    retriever.bm25 = BM25Okapi([tokenize(item["text"]) for item in documents])
    retriever.documents = documents
    retriever.document_tokens = [tokenize(item["text"]) for item in documents]
    results = retriever._bm25_search("RTNETLINK answers: File exists", 2)
    assert results[0].source == "routes.md"


def test_markdown_chunks_include_section_prefix_and_overlap(tmp_path: Path):
    path = tmp_path / "runbook.md"
    path.write_text("# Sample Runbook\n\n## Routing\n\n" + ("route detail " * 40), encoding="utf-8")
    chunks = chunk_markdown(path, chunk_size=100, overlap=20)
    assert len(chunks) > 1
    assert all(chunk.text.startswith("[Sample Runbook / Routing]\n") for chunk in chunks)
    assert chunks[0].text[-15:] in chunks[1].text


def test_rrf_combines_rankings_with_configured_k():
    retriever = object.__new__(HybridRetriever)
    class SettingsStub:
        rrf_k = 60

    retriever.settings = SettingsStub()
    dense = [RetrievedChunk("a", "a.md", "A", "S", 0.8, "a"), RetrievedChunk("b", "b.md", "B", "S", 0.7, "b")]
    lexical = [RetrievedChunk("b", "b.md", "B", "S", 4.0, "b"), RetrievedChunk("c", "c.md", "C", "S", 2.0, "c")]
    fused = retriever._fuse(dense, lexical, 3)
    assert [chunk.chunk_id for chunk in fused] == ["b", "a", "c"]
    assert fused[0].score == 1 / 62 + 1 / 61


def test_quote_verification_rejects_non_verbatim_or_wrong_source():
    retrieved = [RetrievedChunk("Exact RTNETLINK text.", "routes.md", "Routes", "Errors", 1, "1")]
    valid = GeneratedAnswer(
        answer="Inspect the route.",
        citations=[GeneratedCitation(quote="RTNETLINK text.", source="routes.md", section="Errors")],
    )
    invalid = GeneratedAnswer(
        answer="Unsupported.",
        citations=[GeneratedCitation(quote="RTNETLINK answer", source="routes.md", section="Errors")],
    )
    wrong_source = GeneratedAnswer(
        answer="Unsupported.",
        citations=[GeneratedCitation(quote="RTNETLINK text.", source="other.md", section="Errors")],
    )
    assert verify_citations(valid, retrieved)[0]["source"] == "routes.md"
    assert verify_citations(invalid, retrieved) is None
    assert verify_citations(wrong_source, retrieved) is None


def test_golden_set_validates_required_count():
    cases = load_golden_set()
    assert len(cases) >= 30


def test_evaluation_reports_query_where_hybrid_beats_both_baselines():
    class RetrieverStub:
        def retrieve(self, query, mode, limit):
            sources = {
                "bm25": ["other.md", "relevant.md"],
                "dense": ["other.md", "relevant.md"],
                "hybrid": ["relevant.md", "other.md"],
            }[mode]
            return [
                RetrievedChunk(source, source, source, "Section", 1.0, source)
                for source in sources[:limit]
            ]

    case = GoldenCase(
        id="hybrid-win",
        query="sample symptom query",
        kind="symptom",
        relevant_docs=["relevant.md"],
    )
    result = evaluate(RetrieverStub(), [case])
    assert result["hybrid_wins"][0]["id"] == "hybrid-win"
    assert result["hybrid_wins"][0]["reciprocal_rank"] == {
        "bm25": 0.5,
        "dense": 0.5,
        "hybrid": 1.0,
    }


def test_api_benchmark_uses_nearest_rank_p95():
    assert percentile_nearest_rank([12.0, 3.0, 8.0, 4.0, 5.0], 0.95) == 12.0
