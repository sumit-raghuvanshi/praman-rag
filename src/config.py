from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    gemini_api_key: SecretStr | None = None
    chat_model: str = "gemini-3.5-flash-lite"
    embedding_model: str = "gemini-embedding-001"
    embedding_dimensions: int = Field(default=768, ge=1)
    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = "praman_runbooks"
    docs_dir: Path = Path("data/docs")
    bm25_cache_path: Path = Path("data/cache/bm25.pkl")
    chunk_size: int = Field(default=1200, ge=200)
    chunk_overlap: int = Field(default=180, ge=0)
    retrieval_candidates: int = Field(default=20, ge=1, le=100)
    rrf_k: int = Field(default=60, ge=1)
    eval_min_hybrid_mrr: float = Field(default=0.35, ge=0, le=1)
    eval_max_mrr_regression: float = Field(default=0.08, ge=0, le=1)
    api_host: str = "0.0.0.0"
    api_port: int = Field(default=8000, ge=1, le=65535)

    @model_validator(mode="after")
    def validate_chunking(self) -> "Settings":
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE")
        return self

    def require_api_key(self) -> str:
        if self.gemini_api_key is None or not self.gemini_api_key.get_secret_value():
            raise ValueError("GEMINI_API_KEY must be configured for embedding and generation")
        return self.gemini_api_key.get_secret_value()


@lru_cache
def get_settings() -> Settings:
    return Settings()
