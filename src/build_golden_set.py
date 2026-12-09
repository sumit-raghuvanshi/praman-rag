import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

GOLDEN_SET_PATH = Path(__file__).resolve().parents[1] / "data" / "eval" / "golden_set.json"


class GoldenCase(BaseModel):
    id: str = Field(min_length=1)
    query: str = Field(min_length=3)
    kind: Literal["exact_code", "symptom", "mixed"]
    relevant_docs: list[str] = Field(min_length=1)

    @field_validator("relevant_docs")
    @classmethod
    def unique_relevant_docs(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("relevant_docs must not contain duplicates")
        return value


def load_golden_set(path: Path = GOLDEN_SET_PATH) -> list[GoldenCase]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Unable to read golden set at {path}: {exc}") from exc
    if not isinstance(raw, list):
        raise ValueError("Golden set must be a JSON array")
    try:
        cases = [GoldenCase.model_validate(item) for item in raw]
    except ValidationError as exc:
        raise ValueError(f"Golden set schema validation failed: {exc}") from exc
    if len(cases) < 30:
        raise ValueError(f"Golden set must contain at least 30 cases; found {len(cases)}")
    ids = [case.id for case in cases]
    if len(set(ids)) != len(ids):
        raise ValueError("Golden set case IDs must be unique")
    docs_dir = path.resolve().parents[1] / "docs"
    missing_docs = sorted(
        {
            doc
            for case in cases
            for doc in case.relevant_docs
            if not (docs_dir / doc).is_file()
        }
    )
    if missing_docs:
        raise ValueError(f"Golden set references missing runbooks: {', '.join(missing_docs)}")
    return cases


def main() -> None:
    cases = load_golden_set()
    print(f"Golden set valid: {len(cases)} cases")


if __name__ == "__main__":
    main()
