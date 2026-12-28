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

CREDIT_QUERY_TOKENS = (
    "loan",
    "kcc",
    "credit",
    "paccs",
    "waiver",
    "interest",
    "subvention",
    "scale of finance",
    "sof",
    "gold",
)


class KGraphService:
    """Knowledge Graph retrieval service with Neo4j AuraDB and local JSON fallback."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.corpus_paths = (
            Path("data/processed/paddy_schemes.json"),
            Path("data/processed/credit_schemes_kg.json"),
        )
        self._records: list[dict[str, Any]] = []
        self._driver = None
        self._load_local_records()
        self._init_neo4j()

    @staticmethod
    def _is_kerala_excluded(row: dict[str, Any]) -> bool:
        haystack = f"{row.get('title', '')} {row.get('summary', '')} {row.get('scope', '')}".lower()
        return any(term in haystack for term in KERALA_EXCLUDE_TERMS)

    def _load_local_records(self) -> None:
        records: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        for path in self.corpus_paths:
            if not path.exists():
                continue
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(raw, list):
                continue

            for idx, row in enumerate(raw):
                if not isinstance(row, dict) or self._is_kerala_excluded(row):
                    continue
                record_id = str(
                    row.get("id") or f"{path.stem}-{idx}-{row.get('title', '')}"
                )
                if record_id in seen_ids:
                    continue
                seen_ids.add(record_id)
                records.append(row)

        self._records = records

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
        if requested_scope == "central":
            return normalized in ("central", "central_state", "all")
        if requested_scope == "state":
            return normalized in ("state", "central_state", "all")
        return normalized in (requested_scope, "all")

    def _retrieve_from_neo4j(
        self,
        query: str,
        scope: SchemeScope,
        officer_level: str,
        top_k: int,
    ) -> list[SourceEvidence]:
        if self._driver is None:
            return []

        tokens = [t.lower() for t in query.split() if len(t) > 2][:6]
        cypher = """
        MATCH (s:Scheme)
        OPTIONAL MATCH (s)-[:DISBURSED_BY]->(inst:Institution)
        OPTIONAL MATCH (s)-[:GOVERNED_BY]->(comm:Committee)
        OPTIONAL MATCH (s)-[:ADMINISTERED_BY]->(dept:Department)
        OPTIONAL MATCH (s)-[:ESCALATES_TO]->(o:OfficerLevel)
        WITH s,
             collect(DISTINCT inst.name) AS institutions,
             collect(DISTINCT comm.name) AS committees,
             collect(DISTINCT dept.name) AS departments,
             collect(DISTINCT o.code) AS officers
        WHERE ($scope = 'all'
               OR toLower(coalesce(s.scope, 'all')) = toLower($scope)
               OR ($scope = 'state' AND toLower(coalesce(s.scope, '')) = 'central_state')
               OR ($scope = 'central' AND toLower(coalesce(s.scope, '')) = 'central_state'))
        WITH s, institutions, committees, departments, officers,
             reduce(hits = 0, tok IN $tokens |
                hits + CASE
                    WHEN toLower(coalesce(s.title, '') + ' ' + coalesce(s.summary, '') + ' ' + coalesce(s.category, '')) CONTAINS tok
                    THEN 1 ELSE 0 END
             ) AS overlap
        ORDER BY overlap DESC, s.title ASC
        LIMIT $top_k
        RETURN s.title AS title,
               s.url AS url,
               s.summary AS summary,
               institutions,
               committees,
               departments,
               officers,
               overlap
        """
        results: list[SourceEvidence] = []
        default_url = getattr(
            self.settings, "tnau_schemes_url", "https://agritech.tnau.ac.in/"
        )

        try:
            with self._driver.session() as session:
                rows = session.run(
                    cypher,
                    scope=scope,
                    tokens=tokens,
                    top_k=top_k,
                )
                for rec in rows:
                    title = str(rec.get("title") or "Tamil Nadu Paddy Scheme")
                    summary = str(rec.get("summary") or "")
                    url = str(rec.get("url") or default_url)
                    insts = [x for x in (rec.get("institutions") or []) if x]
                    comms = [x for x in (rec.get("committees") or []) if x]
                    offs = [x for x in (rec.get("officers") or []) if x]
                    overlap = int(rec.get("overlap") or 0)

                    officer_chain = (
                        f"Officer({officer_level})"
                        if officer_level and officer_level != "all"
                        else (" -> ".join(offs) if offs else "AAO -> AO/ADA -> JDA")
                    )
                    inst_label = ", ".join(insts) if insts else "TN_Agri"
                    comm_label = ", ".join(comms) if comms else "State_Scheme"
                    graph_path = (
                        f"(Scheme: {title})-[:DISBURSED_BY]->({inst_label})"
                        f"-[:GOVERNED_BY]->({comm_label})-[:ESCALATES_TO]->({officer_chain})"
                    )
                    results.append(
                        SourceEvidence(
                            section_title=title,
                            url=url,
                            retrieval_engine="kgraph",
                            score=round(min(0.95, 0.35 + 0.1 * overlap), 3),
                            excerpt=summary[:600],
                            graph_path=graph_path,
                        )
                    )
        except Exception:
            return []

        return results

    def retrieve(
        self,
        query: str,
        scope: SchemeScope = "all",
        officer_level: str = "all",
        top_k: int = 4,
    ) -> list[SourceEvidence]:
        neo4j_hits = self._retrieve_from_neo4j(query, scope, officer_level, top_k)
        if neo4j_hits:
            return neo4j_hits

        lowered_query = query.lower()
        is_credit_query = any(tok in lowered_query for tok in CREDIT_QUERY_TOKENS)
        query_tokens = {t.lower() for t in query.split() if len(t) > 2}

        scored: list[tuple[float, dict[str, Any]]] = []
        for row in self._records:
            if not self._scope_matches(str(row.get("scope", "all")), scope):
                continue

            title = str(row.get("title", "TNAU Paddy Scheme"))
            summary = str(row.get("summary", ""))
            category = str(row.get("category", ""))
            benefits = "; ".join(row.get("benefits") or [])
            institutions = " ".join(row.get("institutions") or [])
            haystack = f"{title} {category} {summary} {benefits} {institutions}".lower()

            overlap = sum(1 for tok in query_tokens if tok in haystack)
            credit_boost = (
                0.25
                if (
                    is_credit_query
                    and "loan" in category
                    or "credit" in category
                    or "waiver" in category
                )
                else 0.0
            )
            if overlap == 0 and credit_boost == 0.0:
                continue

            score = round(min(0.99, 0.18 + 0.09 * min(overlap, 8) + credit_boost), 3)
            scored.append((score, row))

        scored.sort(key=lambda pair: pair[0], reverse=True)

        results: list[SourceEvidence] = []
        default_url = getattr(
            self.settings, "tnau_schemes_url", "https://agritech.tnau.ac.in/"
        )
        officer_hint = (
            f" -> Officer({officer_level})"
            if officer_level and officer_level != "all"
            else " -> AAO -> ASO/DAO/AO/ADA -> JDA"
        )

        for score, row in scored[:top_k]:
            title = str(row.get("title", "TNAU Paddy Scheme"))
            summary = str(row.get("summary", ""))
            benefits = row.get("benefits") or []
            excerpt = (
                summary
                if not benefits
                else f"{summary} Key points: {'; '.join(str(b) for b in benefits)}."
            )
            graph_path = str(
                row.get("graph_path")
                or f"(Scheme: {title})-[:ADMINISTERED_BY]->(Dept:TN_Agri){officer_hint}"
            )
            url = str(row.get("url") or default_url)

            results.append(
                SourceEvidence(
                    section_title=title,
                    url=url,
                    retrieval_engine="kgraph",
                    score=score,
                    excerpt=excerpt[:600],
                    graph_path=graph_path,
                )
            )

        return results
