import os
from pathlib import Path
from typing import Literal

from fastapi import APIRouter
from neo4j import GraphDatabase
from pydantic import BaseModel

router = APIRouter(tags=["observability"])

SubsystemStatus = Literal["ready", "missing", "unreachable", "error"]
OverallStatus = Literal["ok", "degraded", "down"]


class SubsystemHealth(BaseModel):
    status: SubsystemStatus
    detail: str


class HealthResponse(BaseModel):
    status: OverallStatus
    openai: SubsystemHealth
    faiss: SubsystemHealth
    neo4j: SubsystemHealth


def _check_openai() -> SubsystemHealth:
    key = (os.getenv("OPENAI_API_KEY") or "").strip()
    if not key:
        return SubsystemHealth(status="missing", detail="OPENAI_API_KEY is not set")
    if not key.startswith("sk-"):
        return SubsystemHealth(
            status="error", detail="OPENAI_API_KEY format looks invalid"
        )
    return SubsystemHealth(status="ready", detail="Key present (no live token call)")


def _check_faiss(index_dir: str = "data/faiss_index") -> SubsystemHealth:
    path = Path(index_dir)
    index_file = path / "index.faiss"
    store_file = path / "index.pkl"
    if path.exists() and index_file.is_file() and store_file.is_file():
        return SubsystemHealth(status="ready", detail=f"Index found at {path}")
    return SubsystemHealth(status="missing", detail=f"Missing FAISS files in {path}")


def _check_neo4j() -> SubsystemHealth:
    uri = (os.getenv("NEO4J_URI") or "").strip()
    user = (os.getenv("NEO4J_USERNAME") or "").strip()
    password = (os.getenv("NEO4J_PASSWORD") or "").strip()

    if not (uri and user and password):
        return SubsystemHealth(
            status="missing", detail="Neo4j credentials not configured"
        )

    driver = None
    try:
        driver = GraphDatabase.driver(
            uri,
            auth=(user, password),
            connection_timeout=3.0,
        )
        driver.verify_connectivity()
        return SubsystemHealth(status="ready", detail="Neo4j connectivity verified")
    except Exception as exc:
        return SubsystemHealth(status="unreachable", detail=str(exc)[:160])
    finally:
        if driver is not None:
            driver.close()


@router.get("/health", response_model=HealthResponse)
def get_health() -> HealthResponse:
    openai_health = _check_openai()
    faiss_health = _check_faiss()
    neo4j_health = _check_neo4j()

    statuses = [openai_health.status, faiss_health.status, neo4j_health.status]
    if all(s == "ready" for s in statuses):
        overall: OverallStatus = "ok"
    elif openai_health.status == "ready" and (
        faiss_health.status == "ready" or neo4j_health.status == "ready"
    ):
        overall = "degraded"
    else:
        overall = "down"

    return HealthResponse(
        status=overall,
        openai=openai_health,
        faiss=faiss_health,
        neo4j=neo4j_health,
    )
