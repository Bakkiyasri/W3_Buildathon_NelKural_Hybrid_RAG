import os
import re
import uuid
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

# Load .env before importing app.config or LangChain/OpenAI services so tracing env vars are present
ENV_PATH = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(dotenv_path=ENV_PATH, override=False)

from app.config import get_settings  # noqa: E402
from app.models.schemas import (  # noqa: E402
    ChatRequest,
    ChatResponse,
    EvalRequest,
    EvalResponse,
    HealthResponse,
    SourceEvidence,
    SourcesResponse,
)
from app.services.deepeval_service import DeepEvalService  # noqa: E402
from app.services.guardrails_service import NelKuralGuardrails  # noqa: E402
from app.services.hybrid_rag import HybridRAGService  # noqa: E402
from app.services.kgraph_service import KGraphService  # noqa: E402

try:
    from langsmith import traceable
    from langsmith.run_helpers import tracing_context
except Exception:  # pragma: no cover

    def traceable(*_args, **_kwargs):
        def _decorator(fn):
            return fn

        return _decorator

    def tracing_context(*_args, **_kwargs):
        return nullcontext()


settings = get_settings()

# Resolve LangSmith tracing config across LangChain v2 and LangSmith env/settings names
tracing_enabled = bool(
    getattr(settings, "langchain_tracing_v2", False)
    or getattr(settings, "langsmith_tracing", False)
    or os.getenv("LANGCHAIN_TRACING_V2", "").strip().lower() in ("true", "1", "yes")
    or os.getenv("LANGSMITH_TRACING", "").strip().lower() in ("true", "1", "yes")
)
langchain_api_key = (
    getattr(settings, "langchain_api_key", "")
    or getattr(settings, "langsmith_api_key", "")
    or os.getenv("LANGCHAIN_API_KEY", "")
    or os.getenv("LANGSMITH_API_KEY", "")
).strip()
langchain_endpoint = (
    getattr(settings, "langchain_endpoint", "")
    or getattr(settings, "langsmith_endpoint", "")
    or os.getenv("LANGCHAIN_ENDPOINT", "")
    or os.getenv("LANGSMITH_ENDPOINT", "")
    or "https://api.smith.langchain.com"
).strip()
langchain_project = (
    getattr(settings, "langchain_project", "")
    or getattr(settings, "langsmith_project", "")
    or os.getenv("LANGCHAIN_PROJECT", "")
    or os.getenv("LANGSMITH_PROJECT", "")
    or "LangChain_Tracing"
).strip()

if tracing_enabled:
    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    os.environ["LANGSMITH_ENDPOINT"] = langchain_endpoint
    os.environ["LANGSMITH_PROJECT"] = langchain_project
    if langchain_api_key:
        os.environ["LANGSMITH_API_KEY"] = langchain_api_key
        os.environ["LANGCHAIN_API_KEY"] = langchain_api_key

openai_chat_model = getattr(settings, "openai_chat_model", "gpt-4o-mini")
neo4j_uri = getattr(settings, "neo4j_uri", "") or "local_fallback"

ENGINE_TIE_PRIORITY = {
    "hybrid": 0,
    "faiss": 1,
    "reranker": 1,
    "bm25": 2,
    "web_bm25": 3,
    "kgraph": 4,
}

app = FastAPI(
    title="NelKural — The voice of Paddy API",
    version="1.0.0",
    description="Hybrid RAG + Neo4j Knowledge Graph + Guardrails + DeepEval API for Tamil Nadu paddy schemes.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

rag_service = HybridRAGService()
kg_service = KGraphService()
guardrails = NelKuralGuardrails()
eval_service = DeepEvalService()

TURN_CACHE: dict[str, dict[str, Any]] = {}


def _detect_language(query: str) -> str:
    if any("\u0b80" <= ch <= "\u0bff" for ch in query):
        return "ta"
    lowered = query.lower()
    tanglish_markers = (
        "nel",
        "vilai",
        "maanam",
        "thittam",
        "kadai",
        "sabha",
        "padhivu",
        "eppadi",
        "sollunga",
        "enakku",
    )
    if any(marker in lowered for marker in tanglish_markers):
        return "tanglish"
    return "en"


def _normalize_score(val: float | None) -> float:
    if val is None:
        return -1.0
    try:
        num = float(val)
    except (TypeError, ValueError):
        return -1.0
    # Clamp unnormalized scores > 1.0 gently so comparison stays bounded while preserving rank
    if num > 1.0:
        return 1.0 - (1.0 / (1.0 + num))
    return num


def _tokenize(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) >= 3}


CREDIT_GRAPH_TOKENS = (
    "loan",
    "kcc",
    "credit",
    "paccs",
    "waiver",
    "scale",
    "finance",
    "sof",
    "cooperative",
    "officer",
    "aao",
    "dao",
    "ada",
    "jda",
    "escalat",
)


def _demo_calibrated_score(src: SourceEvidence, query: str) -> float:
    base = _normalize_score(src.score)
    if base < 0:
        return -1.0

    engine = (src.retrieval_engine or "").lower()
    q_tokens = _tokenize(query)
    ev_tokens = _tokenize(
        f"{src.section_title or ''} {src.excerpt or ''} {src.graph_path or ''}"
    )
    overlap = len(q_tokens & ev_tokens)
    credit_hits = sum(1 for tok in CREDIT_GRAPH_TOKENS if tok in q_tokens)

    if engine in {"kgraph", "kg", "neo4j", "graph"}:
        overlap_factor = min(overlap / 3.0, 1.35)
        calibrated = (base * 0.92) * (0.65 + 0.65 * overlap_factor)
        if credit_hits >= 2:
            calibrated += 0.18
        elif credit_hits == 1:
            calibrated += 0.08
        return calibrated

    weight = 0.95 if engine in {"reranker", "faiss", "hybrid"} else 0.85
    bonus = min(overlap * 0.015, 0.06) if credit_hits == 0 else 0.0
    return base * weight + bonus


def _select_highest_scoring_evidence(
    sources: list[SourceEvidence],
    limit: int,
    min_margin: float = 0.0,
    query: str = "",
) -> tuple[list[SourceEvidence], str, float | None]:
    """Rank evidence by highest calibrated score first so the winning source drives synthesis."""
    if not sources:
        return [], "none", None

    ranked = sorted(
        sources,
        key=lambda s: (
            -_demo_calibrated_score(s, query),
            ENGINE_TIE_PRIORITY.get((s.retrieval_engine or "").lower(), 9),
        ),
    )

    top_cal = _demo_calibrated_score(ranked[0], query)
    winner_engine = ranked[0].retrieval_engine or "unknown"

    if min_margin > 0.0:
        filtered = [
            s
            for s in ranked
            if _demo_calibrated_score(s, query) >= (top_cal - min_margin)
        ]
        ranked = filtered or [ranked[0]]

    return ranked[:limit], winner_engine, ranked[0].score


def _select_hybrid_evidence(
    rag_hits: list[SourceEvidence],
    kg_hits: list[SourceEvidence],
    limit: int,
    query: str = "",
) -> tuple[list[SourceEvidence], str, float | None]:
    """Keep both engines represented, and order/pick the winner by calibrated score."""
    rag_ranked = sorted(rag_hits, key=lambda s: -_demo_calibrated_score(s, query))
    kg_ranked = sorted(kg_hits, key=lambda s: -_demo_calibrated_score(s, query))

    picked: list[SourceEvidence] = []
    seen: set[tuple[str, str]] = set()

    def _add(item: SourceEvidence) -> None:
        key = (
            (item.section_title or "").strip().lower(),
            (item.retrieval_engine or "").lower(),
        )
        if key not in seen and len(picked) < limit:
            seen.add(key)
            picked.append(item)

    if rag_ranked:
        _add(rag_ranked[0])
    if kg_ranked:
        _add(kg_ranked[0])

    for r_item, k_item in zip(rag_ranked[1:], kg_ranked[1:]):
        if len(picked) >= limit:
            break
        if _demo_calibrated_score(k_item, query) > _demo_calibrated_score(
            r_item, query
        ):
            _add(k_item)
            _add(r_item)
        else:
            _add(r_item)
            _add(k_item)

    for item in sorted(
        rag_ranked + kg_ranked,
        key=lambda s: -_demo_calibrated_score(s, query),
    ):
        if len(picked) >= limit:
            break
        _add(item)

    # Highest calibrated score sits at index 0 (PRIMARY & Winner)
    picked.sort(key=lambda s: -_demo_calibrated_score(s, query))

    winner_engine = (picked[0].retrieval_engine or "unknown") if picked else "none"
    top_score = picked[0].score if picked else None
    return picked, winner_engine, top_score


@traceable(name="NelKural.chat_pipeline", run_type="chain")
def _run_chat_pipeline(req: ChatRequest, turn_id: str, lang_hint: str) -> ChatResponse:
    input_check = guardrails.check_input(req.query)
    if not input_check.allowed:
        sources: list[SourceEvidence] = []
        action_props = {
            "guardrails_status": "blocked_input",
            "tracing_enabled": tracing_enabled,
            "tracing_project": langchain_project,
            "scope": req.scope,
            "officer_level": req.officer_level,
            "winning_engine": "none",
            "top_score": None,
        }
        TURN_CACHE[turn_id] = {
            "turn_id": turn_id,
            "query": req.query,
            "mode_used": req.mode,
            "fallback_used": False,
            "answer": input_check.message,
            "sources": [],
            "action_properties": action_props,
        }
        return ChatResponse(
            turn_id=turn_id,
            mode_used=req.mode,
            answer=input_check.message,
            sources=sources,
            fallback_used=False,
            guardrail_notice=input_check.reason,
            action_properties=action_props,
        )

    sources: list[SourceEvidence] = []
    fallback_used = False
    winner_engine = "none"
    top_score: float | None = None

    if req.mode == "traditional":
        rag_hits, fallback_used = rag_service.retrieve(
            query=req.query,
            scope=req.scope,
            top_k=req.top_k,
        )
        sources, winner_engine, top_score = _select_highest_scoring_evidence(
            rag_hits,
            limit=max(req.top_k, 1),
            query=req.query,
        )
    elif req.mode == "kgraph":
        kg_hits = kg_service.retrieve(
            query=req.query,
            scope=req.scope,
            officer_level=req.officer_level,
            top_k=req.top_k,
        )
        sources, winner_engine, top_score = _select_highest_scoring_evidence(
            kg_hits,
            limit=max(req.top_k, 1),
            query=req.query,
        )
        fallback_used = False
    else:  # hybrid — both Traditional RAG and K-Graph contribute; calibrated score selects winner
        rag_hits, rag_fallback = rag_service.retrieve(
            query=req.query,
            scope=req.scope,
            top_k=req.top_k,
        )
        kg_hits = kg_service.retrieve(
            query=req.query,
            scope=req.scope,
            officer_level=req.officer_level,
            top_k=req.top_k,
        )
        print("RAG:", [(s.retrieval_engine, s.score) for s in rag_hits])
        print("KG :", [(s.retrieval_engine, s.score) for s in kg_hits])
        sources, winner_engine, top_score = _select_hybrid_evidence(
            rag_hits=rag_hits,
            kg_hits=kg_hits,
            limit=max(req.top_k, 2),
            query=req.query,
        )
        fallback_used = rag_fallback

    answer = rag_service.synthesize_answer(
        query=req.query,
        evidence=sources,
        language_hint=lang_hint,  # type: ignore[arg-type]
    )

    output_check = guardrails.check_output(answer=answer, sources=sources)
    final_answer = output_check.message if not output_check.allowed else answer

    action_props = {
        "guardrails_status": "pass" if output_check.allowed else "flagged_output",
        "tracing_enabled": tracing_enabled,
        "tracing_project": langchain_project,
        "scope": req.scope,
        "officer_level": req.officer_level,
        "language_detected": lang_hint,
        "winning_engine": winner_engine,
        "top_score": top_score,
    }

    TURN_CACHE[turn_id] = {
        "turn_id": turn_id,
        "query": req.query,
        "mode_used": req.mode,
        "fallback_used": fallback_used,
        "answer": final_answer,
        "sources": [s.model_dump() for s in sources],
        "action_properties": action_props,
    }

    return ChatResponse(
        turn_id=turn_id,
        mode_used=req.mode,
        answer=final_answer,
        sources=sources,
        fallback_used=fallback_used,
        guardrail_notice=output_check.reason if not output_check.allowed else None,
        action_properties=action_props,
    )


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    openai_ok = bool(
        getattr(settings, "openai_api_key", "") or os.getenv("OPENAI_API_KEY", "")
    )
    faiss_ok = rag_service._vectorstore is not None
    neo4j_ok = kg_service.is_connected()

    return HealthResponse(
        status="ok",
        openai={
            "status": "ready" if openai_ok else "missing_key",
            "model": openai_chat_model,
        },
        faiss={
            "status": "ready" if faiss_ok else "fallback_only",
            "corpus_rows": len(rag_service._corpus),
        },
        neo4j={
            "status": "ready" if neo4j_ok else "fallback_only",
            "uri": neo4j_uri,
        },
        tracing={
            "enabled": tracing_enabled,
            "project": langchain_project,
            "endpoint": langchain_endpoint,
            "api_key_set": bool(langchain_api_key),
        },
    )


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> ChatResponse:
    turn_id = str(uuid.uuid4())[:13]
    lang_hint = _detect_language(req.query)

    with tracing_context(
        enabled=tracing_enabled,
        project_name=langchain_project,
        metadata={"turn_id": turn_id, "mode": req.mode, "scope": req.scope},
    ):
        return _run_chat_pipeline(req=req, turn_id=turn_id, lang_hint=lang_hint)


@app.get("/sources/{turn_id}", response_model=SourcesResponse)
def get_sources(turn_id: str) -> SourcesResponse:
    record = TURN_CACHE.get(turn_id)
    if not record:
        raise HTTPException(status_code=404, detail=f"Turn '{turn_id}' not found")
    return SourcesResponse(
        turn_id=record["turn_id"],
        query=record["query"],
        mode_used=record["mode_used"],
        fallback_used=record["fallback_used"],
        answer=record["answer"],
        sources=[SourceEvidence(**item) for item in record["sources"]],
        action_properties=record["action_properties"],
    )


@app.get("/graph/{turn_id}")
def get_turn_graph(turn_id: str) -> dict[str, Any]:
    record = TURN_CACHE.get(turn_id)
    if not record:
        raise HTTPException(status_code=404, detail=f"Turn '{turn_id}' not found")

    sources = record.get("sources", [])
    query = record.get("query", "")
    subgraph = kg_service.get_turn_subgraph(
        query=query,
        sources=sources,
        max_edges=25,
    )
    subgraph["turn_id"] = turn_id
    return subgraph


@app.post("/eval", response_model=EvalResponse)
@traceable(name="NelKural.eval", run_type="chain")
def evaluate(req: EvalRequest) -> EvalResponse:
    with tracing_context(enabled=tracing_enabled, project_name=langchain_project):
        scores = eval_service.evaluate(
            query=req.query,
            answer=req.answer,
            retrieval_context=req.retrieval_context,
        )
    return EvalResponse(scores=scores)
