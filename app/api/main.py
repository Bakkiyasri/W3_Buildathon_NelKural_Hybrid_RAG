import uuid
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.api.health import router as health_router
from app.config import get_settings
from app.models.schemas import (
    ActionProperties,
    LanguageCode,
    RAGMode,
    SchemeScope,
    SourceEvidence,
)
from app.services.evaluator import evaluate_rag_response
from app.services.guardrails import NelKuralGuardrails
from app.services.hybrid_rag import HybridRAGService
from app.services.kg_query import OfficerLevel, Neo4jSchemeQueryService
from app.services.translator import detect_language_style

settings = get_settings()

app = FastAPI(
    title=f"{settings.app_name} API",
    description=settings.app_caption,
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)

guardrails = NelKuralGuardrails()
hybrid_rag = HybridRAGService()
_source_store: dict[str, dict[str, Any]] = {}


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=1)
    mode: RAGMode = "hybrid"
    scope: SchemeScope = "all"
    officer_level: OfficerLevel = "all"
    language: LanguageCode | None = None


class ChatResponse(BaseModel):
    turn_id: str
    app_name: str
    app_caption: str
    mode_used: RAGMode
    scope_used: SchemeScope
    language_detected: LanguageCode
    answer: str
    guardrail_notice: str | None = None
    fallback_used: bool = False
    sources: list[SourceEvidence] = Field(default_factory=list)
    action_properties: ActionProperties


class EvalRequest(BaseModel):
    query: str
    answer: str
    retrieval_context: list[str] = Field(default_factory=list)
    expected_output: str | None = None


@app.post("/chat", response_model=ChatResponse)
def chat_endpoint(req: ChatRequest) -> ChatResponse:
    turn_id = str(uuid.uuid4())[:12]
    lang = req.language or detect_language_style(req.query)

    decision = guardrails.check_input(req.query, trace_id=turn_id)
    if not decision.allowed:
        return ChatResponse(
            turn_id=turn_id,
            app_name=settings.app_name,
            app_caption=settings.app_caption,
            mode_used=req.mode,
            scope_used=req.scope,
            language_detected=lang,
            answer=decision.notice or "Query blocked by NelKural guardrails.",
            guardrail_notice=decision.notice,
            fallback_used=False,
            sources=[],
            action_properties=decision.action_properties,
        )

    sources: list[SourceEvidence] = []
    fallback_used = False

    # 1. Traditional Hybrid RAG (FAISS + BM25 + Rerank + conditional Web-BM25 fallback)
    if req.mode in ("traditional", "hybrid"):
        rag_sources, fallback_used = hybrid_rag.retrieve(
            query=req.query,
            scope=req.scope,
            top_k=4,
        )
        sources.extend(rag_sources)

    # 2. Knowledge Graph (Neo4j Cypher)
    if req.mode in ("kgraph", "hybrid"):
        kg_service: Neo4jSchemeQueryService | None = None
        try:
            kg_service = Neo4jSchemeQueryService()
            kg_sources = kg_service.query_schemes(
                question=req.query,
                scope=req.scope,
                officer_level=req.officer_level,
                limit=4,
            )
            sources.extend(kg_sources)
        except Exception as exc:
            if req.mode == "kgraph":
                raise HTTPException(
                    status_code=503,
                    detail=f"Neo4j K-Graph unavailable: {str(exc)[:160]}",
                ) from exc
        finally:
            if kg_service is not None:
                kg_service.close()

    # 3. Synthesize grounded answer (OpenAI gpt-4o-mini)
    if sources:
        raw_answer = hybrid_rag.synthesize_answer(
            query=req.query,
            evidence=sources,
            language_hint=lang,
        )
    else:
        raw_answer = (
            "No matching Tamil Nadu paddy scheme records were found in the current index. "
            "Try running ingestion or switching retrieval mode to Hybrid."
        )

    contexts = [s.excerpt for s in sources]
    grounded_answer, is_grounded = guardrails.check_output(raw_answer, contexts)

    action_props = decision.action_properties
    action_props.deepeval_scores["grounded_heuristic"] = 1.0 if is_grounded else 0.0

    _source_store[turn_id] = {
        "turn_id": turn_id,
        "mode_used": req.mode,
        "fallback_used": fallback_used,
        "sources": [s.model_dump() for s in sources],
        "action_properties": action_props.model_dump(),
    }

    return ChatResponse(
        turn_id=turn_id,
        app_name=settings.app_name,
        app_caption=settings.app_caption,
        mode_used=req.mode,
        scope_used=req.scope,
        language_detected=lang,
        answer=grounded_answer,
        guardrail_notice=decision.notice,
        fallback_used=fallback_used,
        sources=sources,
        action_properties=action_props,
    )


@app.get("/sources/{turn_id}")
def get_sources(turn_id: str) -> dict[str, Any]:
    payload = _source_store.get(turn_id)
    if not payload:
        raise HTTPException(
            status_code=404, detail=f"No sources cached for turn_id={turn_id}"
        )
    return payload


@app.get("/escalation")
def get_escalation(scheme: str = "Seed Village") -> dict[str, str]:
    kg_service: Neo4jSchemeQueryService | None = None
    try:
        kg_service = Neo4jSchemeQueryService()
        return kg_service.escalation_lookup(scheme)
    except Exception:
        return {
            "village_aao": "Assistant Agricultural Officer (AAO)",
            "block": "ASO / DAO / AO / ADA",
            "district_jda": "Joint Director of Agriculture (JDA)",
        }
    finally:
        if kg_service is not None:
            kg_service.close()


@app.post("/eval")
def run_eval(req: EvalRequest) -> dict[str, Any]:
    return evaluate_rag_response(
        query=req.query,
        answer=req.answer,
        retrieval_context=req.retrieval_context,
        expected_output=req.expected_output,
    )
