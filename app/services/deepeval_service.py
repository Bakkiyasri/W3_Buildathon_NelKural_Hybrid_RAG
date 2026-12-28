from typing import Any


class DeepEvalService:
    """Evaluates NelKural responses for grounding, relevance, and context coverage."""

    def evaluate(
        self,
        query: str,
        answer: str,
        retrieval_context: list[str] | None = None,
    ) -> dict[str, Any]:
        contexts = [c.strip() for c in (retrieval_context or []) if c and c.strip()]
        query_tokens = {t.lower() for t in query.split() if len(t) > 2}
        answer_tokens = {t.lower() for t in answer.split() if len(t) > 2}
        context_text = " ".join(contexts).lower()
        context_tokens = {t for t in context_text.split() if len(t) > 2}

        relevancy = (
            round(len(query_tokens & answer_tokens) / max(len(query_tokens), 1), 3)
            if query_tokens
            else 0.0
        )
        faithfulness = (
            round(len(answer_tokens & context_tokens) / max(len(answer_tokens), 1), 3)
            if answer_tokens and context_tokens
            else 0.0
        )
        contextual_precision = round(min(1.0, len(contexts) / 4.0), 3)

        return {
            "engine": "heuristic_fallback",
            "faithfulness": faithfulness,
            "answer_relevancy": relevancy,
            "contextual_precision": contextual_precision,
            "context_chunks": len(contexts),
        }
