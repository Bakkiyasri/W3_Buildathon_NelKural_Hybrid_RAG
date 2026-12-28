from typing import Any, Literal
from pydantic import BaseModel, Field

LanguageCode = Literal["en", "ta", "tanglish"]
RetrievalMode = Literal["traditional", "kgraph", "hybrid"]
SchemeScope = Literal["all", "state", "central"]


class SourceEvidence(BaseModel):
    section_title: str
    url: str
    retrieval_engine: str
    score: float | None = None
    excerpt: str = ""
    graph_path: str | None = None


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=1)
    mode: RetrievalMode = "hybrid"
    scope: SchemeScope = "all"
    officer_level: str = "all"
    top_k: int = Field(default=4, ge=1, le=20)


class ChatResponse(BaseModel):
    turn_id: str
    mode_used: RetrievalMode
    answer: str
    sources: list[SourceEvidence] = Field(default_factory=list)
    fallback_used: bool = False
    guardrail_notice: str | None = None
    action_properties: dict[str, Any] = Field(default_factory=dict)


class SourcesResponse(BaseModel):
    turn_id: str
    query: str
    mode_used: RetrievalMode
    fallback_used: bool = False
    answer: str
    sources: list[SourceEvidence] = Field(default_factory=list)
    action_properties: dict[str, Any] = Field(default_factory=dict)


class HealthResponse(BaseModel):
    status: str
    openai: dict[str, Any]
    faiss: dict[str, Any]
    neo4j: dict[str, Any]
    tracing: dict[str, Any]


class EvalRequest(BaseModel):
    query: str
    answer: str
    retrieval_context: list[str] = Field(default_factory=list)


class EvalResponse(BaseModel):
    scores: dict[str, Any]
