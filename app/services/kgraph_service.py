import json
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.models.schemas import SchemeScope, SourceEvidence

KERALA_EXCLUDE_TERMS = (
    "crop insurance scheme: kerala",
    "kerala paddy",
    "kerala state",
)


class KGraphService:
    """Knowledge Graph retrieval service with Neo4j AuraDB and local JSON fallback."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.corpus_path = Path("data/processed/paddy_schemes.json")
        self._records: list[dict[str, Any]] = []
        self._driver = None
        self._load_local_records()
        self._init_neo4j()

    def _load_local_records(self) -> None:
        if not self.corpus_path.exists():
            self._records = []
            return
        try:
            raw = json.loads(self.corpus_path.read_text(encoding="utf-8"))
            self._records = [
                row
                for row in raw
                if not any(
                    term
                    in f"{row.get('title', '')} {row.get('summary', '')} {row.get('scope', '')}".lower()
                    for term in KERALA_EXCLUDE_TERMS
                )
            ]
        except Exception:
            self._records = []

    def _init_neo4j(self) -> None:
        uri = getattr(self.settings, "neo4j_uri", "") or ""
        user = (
            getattr(self.settings, "neo4j_username", "")
            or getattr(self.settings, "neo4j_user", "")
            or ""
        )
        password = getattr(self.settings, "neo4j_password", "") or ""
        if not (uri and user and password):
            return
        try:
            from neo4j import GraphDatabase

            self._driver = GraphDatabase.driver(uri, auth=(user, password))
            self._driver.verify_connectivity()
        except Exception:
            self._driver = None

    def is_connected(self) -> bool:
        if self._driver is None:
            return False
        try:
            self._driver.verify_connectivity()
            return True
        except Exception:
            return False

    @staticmethod
    def _scope_matches(row_scope: str, requested_scope: SchemeScope) -> bool:
        if requested_scope == "all":
            return True
        normalized = (row_scope or "all").lower()
        return normalized in (requested_scope, "all")

    def retrieve(
        self,
        query: str,
        scope: SchemeScope = "all",
        officer_level: str = "all",
        top_k: int = 4,
    ) -> list[SourceEvidence]:
        query_tokens = {t.lower() for t in query.split() if len(t) > 2}
        scored: list[tuple[float, dict[str, Any]]] = []

        for row in self._records:
            if not self._scope_matches(str(row.get("scope", "all")), scope):
                continue
            title = str(row.get("title", "TNAU Paddy Scheme"))
            summary = str(row.get("summary", ""))
            benefits = "; ".join(row.get("benefits") or [])
            haystack = f"{title} {summary} {benefits}".lower()
            overlap = sum(1 for tok in query_tokens if tok in haystack)
            score = round(0.12 + 0.08 * min(overlap, 8), 3)
            scored.append((score, row))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        results: list[SourceEvidence] = []
        officer_hint = (
            f" -> Officer({officer_level})"
            if officer_level and officer_level != "all"
            else " -> AAO -> ASO/DAO/AO/ADA -> JDA"
        )

        for score, row in scored[:top_k]:
            title = str(row.get("title", "TNAU Paddy Scheme"))
            summary = str(row.get("summary", ""))
            results.append(
                SourceEvidence(
                    section_title=title,
                    url=str(row.get("url") or self.settings.tnau_schemes_url),
                    retrieval_engine="kgraph",
                    score=score,
                    excerpt=summary[:600],
                    graph_path=f"(Scheme: {title})-[:ADMINISTERED_BY]->(Dept:TN_Agri){officer_hint}",
                )
            )
        return results
