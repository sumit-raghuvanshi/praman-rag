import hashlib
import json
import re
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types
from qdrant_client import QdrantClient, models
from rank_bm25 import BM25Okapi

from src.config import get_settings

TOKEN_PATTERN = re.compile(r"[A-Za-z0-9]+(?:[._:/-][A-Za-z0-9]+)*")
HEADING_PATTERN = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")


@dataclass
class Chunk:
    chunk_id: str
    text: str
    source: str
    title: str
    section: str


def tokenize(text: str) -> list[str]:
    return [match.group(0).lower() for match in TOKEN_PATTERN.finditer(text)]


def _split_long_section(text: str, chunk_size: int, overlap: int) -> list[str]:
    if len(text) <= chunk_size:
        return [text]
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        if end < len(text):
            boundary = text.rfind(" ", start, end)
            if boundary > start + chunk_size // 2:
                end = boundary
        part = text[start:end].strip()
        if part:
            chunks.append(part)
        if end >= len(text):
            break
        start = max(start + 1, end - overlap)
    return chunks


def chunk_markdown(path: Path, chunk_size: int, overlap: int) -> list[Chunk]:
    text = path.read_text(encoding="utf-8")
    title = path.stem.replace("-", " ").replace("_", " ").title()
    sections: list[tuple[str, list[str]]] = []
    section = "Overview"
    body_lines: list[str] = []

    for line in text.splitlines():
        match = HEADING_PATTERN.match(line)
        if match:
            if body_lines:
                sections.append((section, body_lines))
            heading = match.group(2).strip()
            if not sections and match.group(1) == "#":
                title = heading
            section = heading
            body_lines = []
        else:
            body_lines.append(line)
    if body_lines:
        sections.append((section, body_lines))

    chunks: list[Chunk] = []
    for section_name, lines in sections:
        body = "\n".join(line.rstrip() for line in lines).strip()
        if not body:
            continue
        prefix = f"[{title} / {section_name}]\n"
        budget = max(1, chunk_size - len(prefix))
        for part in _split_long_section(body, budget, min(overlap, budget - 1)):
            chunk_text = prefix + part
            digest = hashlib.sha256(
                f"{path.as_posix()}:{section_name}:{len(chunks)}:{chunk_text}".encode("utf-8")
            ).hexdigest()
            chunks.append(
                Chunk(
                    chunk_id=digest,
                    text=chunk_text,
                    source=path.name,
                    title=title,
                    section=section_name,
                )
            )
    return chunks


def _embed_batch(client: genai.Client, texts: list[str], model: str, dimensions: int) -> list[list[float]]:
    response = client.models.embed_content(
        model=model,
        contents=texts,
        config=types.EmbedContentConfig(output_dimensionality=dimensions),
    )
    if not response.embeddings or len(response.embeddings) != len(texts):
        raise RuntimeError("Embedding provider returned an incomplete batch")
    vectors = [embedding.values for embedding in response.embeddings]
    if any(vector is None or len(vector) != dimensions for vector in vectors):
        raise RuntimeError(f"Embedding provider did not return vectors of dimension {dimensions}")
    return [list(vector) for vector in vectors if vector is not None]


def _corpus_fingerprint(paths: list[Path], chunk_size: int, overlap: int, model: str, dimensions: int) -> str:
    digest = hashlib.sha256()
    digest.update(f"{chunk_size}:{overlap}:{model}:{dimensions}".encode("utf-8"))
    for path in paths:
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


def ingest_corpus() -> int:
    settings = get_settings()
    api_key = settings.require_api_key()
    docs_dir = settings.docs_dir
    paths = sorted(docs_dir.glob("*.md"))
    if not paths:
        raise FileNotFoundError(f"No Markdown runbooks found in {docs_dir}")

    chunks = [
        chunk
        for path in paths
        for chunk in chunk_markdown(path, settings.chunk_size, settings.chunk_overlap)
    ]
    if not chunks:
        raise ValueError(f"No non-empty sections found in {docs_dir}")

    qdrant = QdrantClient(url=settings.qdrant_url, timeout=30)
    for attempt in range(5):
        try:
            qdrant.get_collections()
            break
        except Exception as exc:
            if attempt == 4:
                raise RuntimeError(f"Unable to connect to Qdrant at {settings.qdrant_url}") from exc
            time.sleep(2**attempt)

    fingerprint = _corpus_fingerprint(
        paths,
        settings.chunk_size,
        settings.chunk_overlap,
        settings.embedding_model,
        settings.embedding_dimensions,
    )
    cache_path = settings.bm25_cache_path
    if cache_path.exists() and qdrant.collection_exists(settings.qdrant_collection):
        cache_data = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(cache_data, dict) and cache_data.get("fingerprint") == fingerprint:
            print(f"Runbook index is current ({len(chunks)} chunks); skipping ingestion")
            return len(chunks)

    client = genai.Client(api_key=api_key)
    points: list[models.PointStruct] = []
    batch_size = 64
    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        vectors = _embed_batch(
            client,
            [chunk.text for chunk in batch],
            settings.embedding_model,
            settings.embedding_dimensions,
        )
        for chunk, vector in zip(batch, vectors, strict=True):
            points.append(
                models.PointStruct(
                    id=str(uuid.uuid5(uuid.NAMESPACE_URL, chunk.chunk_id)),
                    vector=vector,
                    payload=asdict(chunk),
                )
            )

    if qdrant.collection_exists(settings.qdrant_collection):
        qdrant.delete_collection(settings.qdrant_collection)
    qdrant.create_collection(
        collection_name=settings.qdrant_collection,
        vectors_config=models.VectorParams(
            size=settings.embedding_dimensions,
            distance=models.Distance.COSINE,
        ),
    )
    qdrant.upsert(collection_name=settings.qdrant_collection, points=points, wait=True)

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_data: dict[str, Any] = {
        "version": 1,
        "fingerprint": fingerprint,
        "documents": [asdict(chunk) for chunk in chunks],
        "tokens": [tokenize(chunk.text) for chunk in chunks],
    }
    temporary_path = cache_path.with_suffix(cache_path.suffix + ".tmp")
    with temporary_path.open("w", encoding="utf-8") as file:
        json.dump(cache_data, file, ensure_ascii=False)
    temporary_path.replace(cache_path)
    print(f"Ingested {len(chunks)} chunks from {len(paths)} Markdown runbooks")
    return len(chunks)


def load_bm25_cache(cache_path: Path) -> tuple[BM25Okapi, list[dict[str, Any]]]:
    try:
        cache_data = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Unable to load BM25 cache at {cache_path}: {exc}") from exc
    if not isinstance(cache_data, dict) or cache_data.get("version") != 1:
        raise ValueError("BM25 cache version is unsupported; run python -m src.ingest")
    documents = cache_data.get("documents")
    tokens = cache_data.get("tokens")
    if not documents or len(documents) != len(tokens):
        raise ValueError("BM25 cache is empty or inconsistent; run python -m src.ingest")
    return BM25Okapi(tokens), documents


if __name__ == "__main__":
    ingest_corpus()
