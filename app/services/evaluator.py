from typing import Any

from app.config import get_settings


def evaluate_rag_response(
    query: str,
    answer: str,
    retrieval_context: list[str],
    expected_output: str | None = None,
) -> dict[str, Any]:
    """Run DeepEval RAG metrics using OpenAI gpt-4o-mini as judge."""
    settings = get_settings()
    contexts = retrieval_context or ["No retrieved context available."]

    try:
        from deepeval.metrics import (
            AnswerRelevancyMetric,
            ContextualPrecisionMetric,
            FaithfulnessMetric,
        )
        from deepeval.test_case import LLMTestCase

        judge_model = settings.openai_chat_model  # gpt-4o-mini
        test_case = LLMTestCase(
            input=query,
            actual_output=answer,
            expected_output=expected_output or answer,
            retrieval_context=contexts,
        )

        faith = FaithfulnessMetric(
            threshold=0.7, model=judge_model, include_reason=True
        )
        relevancy = AnswerRelevancyMetric(
            threshold=0.7, model=judge_model, include_reason=True
        )
        precision = ContextualPrecisionMetric(
            threshold=0.7, model=judge_model, include_reason=True
        )

        faith.measure(test_case)
        relevancy.measure(test_case)
        precision.measure(test_case)

        return {
            "status": "ok",
            "judge_model": judge_model,
            "scores": {
                "faithfulness": round(float(faith.score or 0.0), 4),
                "answer_relevancy": round(float(relevancy.score or 0.0), 4),
                "contextual_precision": round(float(precision.score or 0.0), 4),
            },
            "reasons": {
                "faithfulness": faith.reason,
                "answer_relevancy": relevancy.reason,
                "contextual_precision": precision.reason,
            },
        }
    except Exception as exc:
        # Lightweight deterministic fallback if DeepEval isn't installed in a minimal env
        overlap = sum(
            1
            for tok in set(query.lower().split())
            if len(tok) > 3 and tok in answer.lower()
        )
        approx = min(1.0, round(0.45 + 0.1 * overlap, 3))
        return {
            "status": "fallback_heuristic",
            "error": str(exc)[:180],
            "scores": {
                "faithfulness": approx,
                "answer_relevancy": approx,
                "contextual_precision": round(approx * 0.9, 3),
            },
        }
