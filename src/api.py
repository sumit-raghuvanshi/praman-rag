import time
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from google import genai
from google.genai.errors import APIError
from pydantic import BaseModel, Field
from qdrant_client import QdrantClient

from src.citations import generate_answer
from src.config import get_settings
from src.ingest import load_bm25_cache
from src.retrieve import HybridRetriever

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    api_key = settings.require_api_key()
    dense_client = genai.Client(api_key=api_key)
    qdrant = QdrantClient(url=settings.qdrant_url, timeout=10)
    if not qdrant.collection_exists(settings.qdrant_collection):
        raise RuntimeError(
            f"Qdrant collection {settings.qdrant_collection!r} is missing; run python -m src.ingest"
        )
    bm25, documents = load_bm25_cache(settings.bm25_cache_path)
    app.state.retriever = HybridRetriever(dense_client, qdrant, bm25, documents, settings)
    app.state.gemini_client = dense_client
    app.state.ready = True
    yield
    app.state.ready = False
    qdrant.close()
    dense_client.close()


app = FastAPI(
    title="Praman RAG",
    description="Evidence-verified hybrid troubleshooting for Linux networking runbooks.",
    version="1.0.0",
    lifespan=lifespan,
)


class QueryRequest(BaseModel):
    query: str = Field(min_length=3, max_length=2000)
    mode: Literal["hybrid", "dense", "bm25"] = "hybrid"
    top_k: int = Field(default=5, ge=1, le=10)


@app.get("/health")
def health(request: Request) -> dict[str, str]:
    if not getattr(request.app.state, "ready", False):
        raise HTTPException(status_code=503, detail="Retrieval service is not ready")
    return {"status": "ok"}


@app.post("/query")
def query(request: QueryRequest, http_request: Request) -> dict:
    if not getattr(http_request.app.state, "ready", False):
        raise HTTPException(status_code=503, detail="Retrieval service is not ready")
    started = time.perf_counter()
    try:
        retriever: HybridRetriever = http_request.app.state.retriever
        retrieved = retriever.retrieve(
            request.query,
            mode=request.mode,
            limit=max(request.top_k, settings.retrieval_candidates),
        )[: request.top_k]
        result = generate_answer(
            request.query,
            retrieved,
            http_request.app.state.gemini_client,
            settings,
        )
    except APIError as exc:
        raise HTTPException(
            status_code=502,
            detail="Generative AI provider request failed",
        ) from exc
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {
        "answer": result.answer,
        "citations": result.citations,
        "citations_verified": result.verified,
        "mode": request.mode,
        "latency_ms": round((time.perf_counter() - started) * 1000, 2),
        "token_usage": result.usage,
    }
