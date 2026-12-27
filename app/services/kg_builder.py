from typing import Any
from neo4j import GraphDatabase

from app.config import get_settings
from app.services.scheme_parser import ParsedScheme


class Neo4jSchemeGraphBuilder:
    """Ingests TN-applicable ParsedScheme records into Neo4j using MERGE."""

    def __init__(self) -> None:
        self.settings = get_settings()
        if not (self.settings.neo4j_uri and self.settings.neo4j_password):
            raise ValueError("NEO4J_URI and NEO4J_PASSWORD must be configured in .env")
        self.driver = GraphDatabase.driver(
            self.settings.neo4j_uri,
            auth=(self.settings.neo4j_username, self.settings.neo4j_password),
        )

    def close(self) -> None:
        self.driver.close()

    def ensure_constraints(self) -> None:
        queries = [
            "CREATE CONSTRAINT scheme_id_unique IF NOT EXISTS FOR (s:Scheme) REQUIRE s.scheme_id IS UNIQUE",
            "CREATE CONSTRAINT category_name_unique IF NOT EXISTS FOR (c:Category) REQUIRE c.name IS UNIQUE",
            "CREATE CONSTRAINT officer_key_unique IF NOT EXISTS FOR (o:Officer) REQUIRE o.key IS UNIQUE",
        ]
        for q in queries:
            self.driver.execute_query(q)

    def ingest_schemes(self, schemes: list[ParsedScheme]) -> dict[str, int]:
        self.ensure_constraints()
        ingested = 0
        skipped_kerala = 0

        cypher = """
        UNWIND $rows AS row
        MERGE (s:Scheme {scheme_id: row.scheme_id})
        SET s.title = row.title,
            s.scope = row.scope,
            s.summary = row.summary,
            s.anchor_url = row.anchor_url,
            s.tracing_enabled = row.tracing_enabled,
            s.guardrails_checked = row.guardrails_checked,
            s.deepeval_ready = row.deepeval_ready

        MERGE (c:Category {name: row.category})
        MERGE (s)-[:BELONGS_TO_CATEGORY]->(c)

        FOREACH (benefit IN row.benefits |
            MERGE (b:Benefit {text: benefit})
            MERGE (s)-[:HAS_BENEFIT]->(b)
        )

        FOREACH (elig IN row.eligibility |
            MERGE (e:Eligibility {text: elig})
            MERGE (s)-[:REQUIRES_ELIGIBILITY]->(e)
        )

        MERGE (o_v:Officer {key: 'village:' + row.officer_village})
        SET o_v.tier = 'village', o_v.role = row.officer_village
        MERGE (s)-[:CONTACT_OFFICER {level: 'village'}]->(o_v)

        MERGE (o_b:Officer {key: 'block:' + row.officer_block})
        SET o_b.tier = 'block', o_b.role = row.officer_block
        MERGE (s)-[:CONTACT_OFFICER {level: 'block'}]->(o_b)

        MERGE (o_d:Officer {key: 'district:' + row.officer_district})
        SET o_d.tier = 'district', o_d.role = row.officer_district
        MERGE (s)-[:CONTACT_OFFICER {level: 'district'}]->(o_d)
        """

        rows: list[dict[str, Any]] = []
        for s in schemes:
            if s.is_kerala_excluded:
                skipped_kerala += 1
                continue
            rows.append(
                {
                    "scheme_id": s.scheme_id,
                    "title": s.title,
                    "category": s.category,
                    "scope": s.scope,
                    "summary": s.summary,
                    "anchor_url": s.anchor_url,
                    "benefits": s.benefits_and_subsidies[:5],
                    "eligibility": s.eligibility_conditions[:5],
                    "officer_village": s.officers.village_level,
                    "officer_block": s.officers.block_level,
                    "officer_district": s.officers.district_level,
                    "tracing_enabled": s.action_properties.tracing_enabled,
                    "guardrails_checked": True,
                    "deepeval_ready": s.action_properties.deepeval_ready,
                }
            )
            ingested += 1

        if rows:
            self.driver.execute_query(cypher, rows=rows)

        return {"ingested_schemes": ingested, "skipped_kerala": skipped_kerala}
