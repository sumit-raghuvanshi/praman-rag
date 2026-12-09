import json
from dataclasses import dataclass
from typing import Any

from google import genai
from google.genai import types
from pydantic import BaseModel, Field, ValidationError

from src.config import Settings, get_settings
from src.retrieve import RetrievedChunk


class GeneratedCitation(BaseModel):
    quote: str = Field(min_length=1)
    source: str = Field(min_length=1)
    section: str = Field(min_length=1)


class GeneratedAnswer(BaseModel):
    answer: str = Field(min_length=1)
    citations: list[GeneratedCitation] = Field(min_length=1)


@dataclass
class AnswerResult:
    answer: str
    citations: list[dict[str, str]]
    usage: dict[str, int | None]
    verified: bool


def verify_citations(
    generated: GeneratedAnswer,
    retrieved: list[RetrievedChunk],
) -> list[dict[str, str]] | None:
    verified: list[dict[str, str]] = []
    for citation in generated.citations:
        match = next(
            (
                chunk
                for chunk in retrieved
                if citation.quote in chunk.text
                and citation.source == chunk.source
                and citation.section == chunk.section
            ),
            None,
        )
        if match is None:
            return None
        verified.append(
            {
                "quote": citation.quote,
                "source": match.source,
                "title": match.title,
                "section": match.section,
            }
        )
    return verified


def generate_answer(
    query: str,
    retrieved: list[RetrievedChunk],
    client: genai.Client,
    settings: Settings | None = None,
) -> AnswerResult:
    active_settings = settings or get_settings()
    if not retrieved:
        return AnswerResult(
            answer="I could not find relevant evidence in the indexed runbooks.",
            citations=[],
            usage={"input_tokens": None, "output_tokens": None},
            verified=True,
        )

    evidence = [
        {
            "source": chunk.source,
            "title": chunk.title,
            "section": chunk.section,
            "text": chunk.text,
        }
        for chunk in retrieved
    ]
    prompt = (
        "You are a Linux networking runbook assistant. Answer only from the supplied evidence. "
        "If it does not support a useful answer, say so and cite the most relevant evidence. "
        "Return JSON with keys answer and citations. Each citation must contain source, section, "
        "and quote. Quotes must be copied exactly, including punctuation, from one supplied text. "
        "Keep the answer concise, distinguish evidence from suggested diagnostic steps, and do not "
        "invent commands, outcomes, or environment details. Every citation must refer to its "
        "evidence item's exact source and section.\n\n"
        f"Question: {query}\nEvidence:\n{json.dumps(evidence, ensure_ascii=False)}"
    )
    response = client.models.generate_content(
        model=active_settings.chat_model,
        contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    raw_text = response.text
    if not raw_text:
        raise RuntimeError("Generative model returned an empty response")
    try:
        generated = GeneratedAnswer.model_validate_json(raw_text)
    except ValidationError as exc:
        raise RuntimeError("Generative model returned invalid answer JSON") from exc

    citations = verify_citations(generated, retrieved)
    usage_metadata: Any = response.usage_metadata
    usage = {
        "input_tokens": getattr(usage_metadata, "prompt_token_count", None),
        "output_tokens": getattr(usage_metadata, "candidates_token_count", None),
    }
    if citations is None:
        return AnswerResult(
            answer="I could not verify the generated citations against the retrieved runbooks, so I am withholding the answer.",
            citations=[],
            usage=usage,
            verified=False,
        )
    return AnswerResult(
        answer=generated.answer,
        citations=citations,
        usage=usage,
        verified=True,
    )
