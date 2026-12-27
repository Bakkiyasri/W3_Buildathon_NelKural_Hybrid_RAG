from typing import Literal
from neo4j import GraphDatabase

from app.config import get_settings
from app.models.schemas import SchemeScope, SourceEvidence

OfficerLevel = Literal["village", "block", "district", "all"]


class Neo4jSchemeQueryService:
    """Queries Neo4j for scheme benefits, eligibility, and officer escalation paths."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.driver = GraphDatabase.driver(
            self.settings.neo4j_uri,
            auth=(self.settings.neo4j_username, self.settings.neo4j_password),
        )

    def close(self) -> None:
        self.driver.close()

    def query_schemes(
        self,
        question: str,
        scope: SchemeScope = "all",
        officer_level: OfficerLevel = "all",
        limit: int = 5,
    ) -> list[SourceEvidence]:
        cypher = """
        MATCH (s:Scheme)
        WHERE ($scope = 'all' OR s.scope = $scope OR s.scope = 'all')
          AND (
            toLower(s.title) CONTAINS toLower($q)
            OR toLower(s.summary) CONTAINS toLower($q)
            OR EXISTS {
              MATCH (s)-[:HAS_BENEFIT]->(b:Benefit)
              WHERE toLower(b.text) CONTAINS toLower($q)
            }
          )
        OPTIONAL MATCH (s)-[:BELONGS_TO_CATEGORY]->(c:Category)
        OPTIONAL MATCH (s)-[rel:CONTACT_OFFICER]->(o:Officer)
        WHERE ($level = 'all' OR rel.level = $level)
        OPTIONAL MATCH (s)-[:HAS_BENEFIT]->(b:Benefit)
        RETURN s.title AS title,
               s.anchor_url AS url,
               c.name AS category,
               collect(DISTINCT b.text)[0..3] AS benefits,
               collect(DISTINCT rel.level + ': ' + o.role) AS officers
        LIMIT $limit
        """
        # Use first salient keyword if full question is long
        tokens = [w for w in question.split() if len(w) > 3]
        keyword = tokens[0] if tokens else question
        records, _, _ = self.driver.execute_query(
            cypher,
            q=keyword,
            scope=scope,
            level=officer_level,
            limit=limit,
        )

        results: list[SourceEvidence] = []
        for rec in records:
            title = rec["title"] or "TNAU Paddy Scheme"
            officers_str = ", ".join(rec["officers"] or [])
            benefits_str = "; ".join(rec["benefits"] or [])
            results.append(
                SourceEvidence(
                    section_title=title,
                    url=rec["url"] or self.settings.tnau_schemes_url,
                    retrieval_engine="kgraph",
                    score=1.0,
                    excerpt=f"Category: {rec['category']} | Benefits: {benefits_str} | Officers: {officers_str}",
                    graph_path=f"({title})-[:CONTACT_OFFICER]->({officers_str})",
                )
            )
        return results

    def escalation_lookup(self, scheme_keyword: str) -> dict[str, str]:
        """Fast AAO -> Block -> JDA lookup for the quick-escalation buildathon drawer."""
        cypher = """
        MATCH (s:Scheme)-[rel:CONTACT_OFFICER]->(o:Officer)
        WHERE toLower(s.title) CONTAINS toLower($kw)
        RETURN s.title AS scheme, rel.level AS level, o.role AS role
        LIMIT 10
        """
        records, _, _ = self.driver.execute_query(cypher, kw=scheme_keyword)
        out: dict[str, str] = {
            "village_aao": "Assistant Agricultural Officer (AAO)",
            "block": "ASO / DAO / AO / ADA",
            "district_jda": "Joint Director of Agriculture (JDA)",
        }
        for rec in records:
            lvl = rec["level"]
            if lvl == "village":
                out["village_aao"] = rec["role"]
            elif lvl == "block":
                out["block"] = rec["role"]
            elif lvl == "district":
                out["district_jda"] = rec["role"]
        return out
