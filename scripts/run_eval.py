import argparse
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.models.schemas import RAGMode, SchemeScope
from app.services.evaluator import evaluate_rag_response
from app.services.guardrails import NelKuralGuardrails
from app.services.hybrid_rag import HybridRAGService
from app.services.kg_query import Neo4jSchemeQueryService
from app.services.translator import detect_language_style

DEFAULT_BENCHMARK = [
    {
        "query": "Who do I contact for Seed Village Scheme at the block level?",
        "expected_output": "Block-level officers such as ASO, DAO, AO, or ADA.",
    },
    {
        "query": "50% cost foundation seeds and 3-day training details",
        "expected_output": "Seed Village Scheme provides foundation/certified seeds at 50% cost with 3-day training.",
    },
    {
        "query": "நெல் SRI சாகுபடி திட்டத்தின் பலன்கள் என்ன?",
        "expected_output": "SRI demonstrations with inputs and implements under Tamil Nadu paddy schemes.",
    },
]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run NelKural DeepEval benchmark suite."
    )
    parser.add_argument(
        "--mode",
        type=str,
        default="hybrid",
        choices=["traditional", "kgraph", "hybrid"],
    )
    parser.add_argument(
        "--scope",
        type=str,
        default="all",
        choices=["all", "state", "central"],
    )
    parser.add_argument(
        "--output",
        type=str,
        default="data/processed/eval_report.json",
    )
    args = parser.parse_args()

    mode: RAGMode = args.mode  # type: ignore[assignment]
    scope: SchemeScope = args.scope  # type: ignore[assignment]

    guardrails = NelKuralGuardrails()
    rag = HybridRAGService()
    rag.load_index()

    results = []
    for item in DEFAULT_BENCHMARK:
        query = item["query"]
        lang = detect_language_style(query)
        decision = guardrails.check_input(query)

        sources = []
        if mode in ("traditional", "hybrid"):
            rag_sources, _ = rag.retrieve(query=query, scope=scope, top_k=4)
            sources.extend(rag_sources)

        if mode in ("kgraph", "hybrid"):
            kg = None
            try:
                kg = Neo4jSchemeQueryService()
                sources.extend(kg.query_schemes(question=query, scope=scope, limit=4))
            except Exception:
                pass
            finally:
                if kg is not None:
                    kg.close()

        contexts = [s.excerpt for s in sources]
        answer = (
            rag.synthesize_answer(query=query, evidence=sources, language_hint=lang)
            if sources
            else "No retrieved context."
        )
        answer, _ = guardrails.check_output(answer, contexts)

        eval_res = evaluate_rag_response(
            query=query,
            answer=answer,
            retrieval_context=contexts,
            expected_output=item.get("expected_output"),
        )
        results.append(
            {
                "query": query,
                "mode": mode,
                "guardrail_status": decision.status,
                "sources_count": len(sources),
                "eval": eval_res,
            }
        )
        print(f"Evaluated: {query[:48]} -> {eval_res.get('scores')}")

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"Saved evaluation report to {out_path}")


if __name__ == "__main__":
    main()
