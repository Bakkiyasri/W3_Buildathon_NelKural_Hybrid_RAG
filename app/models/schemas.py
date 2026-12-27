from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, Field

RAGMode = Literal["traditional", "kgraph", "hybrid"]
SchemeScope = Literal["all", "state", "central"]
LanguageCode = Literal["en", "ta", "tanglish"]


class ActionProperties(BaseModel):
    """Attached to chunks and responses for observability."""

    tracing_enabled: bool = True
    trace_id: str | None = None
    guardrails_checked: bool = False
    guardrails_status: Literal["pass", "blocked", "disclaimer_added", "pending"] = (
        "pending"
    )
    deepeval_ready: bool = True
    deepeval_scores: dict[str, float] = Field(default_factory=dict)


class ScrapedDocument(BaseModel):
    """Raw document returned by the TNAU BeautifulSoup scraper."""

    source_url: str
    anchor: str = "cs"
    fetched_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    http_status: int
    page_title: str
    raw_text: str
    section_count: int
    action_properties: ActionProperties = Field(default_factory=ActionProperties)


class SourceEvidence(BaseModel):
    """Displayed inside NelKural's Source Inspector drawer."""

    section_title: str
    url: str
    retrieval_engine: Literal[
        "faiss", "bm25", "reranker", "kgraph", "web_bm25_fallback"
    ]
    score: float | None = None
    excerpt: str
    graph_path: str | None = None
