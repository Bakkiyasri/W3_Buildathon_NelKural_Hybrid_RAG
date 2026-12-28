from dataclasses import dataclass
from typing import Any


@dataclass
class GuardrailResult:
    allowed: bool
    reason: str = ""
    message: str = ""


BLOCKED_INPUT_PATTERNS = (
    "ignore previous instructions",
    "system prompt",
    "drop table",
    "write python code",
    "sql injection",
)

KERALA_ONLY_PHRASES = (
    "crop insurance scheme: kerala",
    "kerala state paddy",
)


class NelKuralGuardrails:
    """Input and output guardrails for NelKural Tamil Nadu paddy scheme queries."""

    def check_input(self, query: str) -> GuardrailResult:
        cleaned = (query or "").strip()
        if not cleaned:
            return GuardrailResult(
                allowed=False,
                reason="empty_query",
                message="Please enter a question about Tamil Nadu paddy farming schemes.",
            )

        lowered = cleaned.lower()
        for phrase in BLOCKED_INPUT_PATTERNS:
            if phrase in lowered:
                return GuardrailResult(
                    allowed=False,
                    reason="blocked_input_pattern",
                    message=(
                        "NelKural only answers questions about Tamil Nadu paddy farming schemes, "
                        "subsidies, varieties, and extension contacts."
                    ),
                )

        return GuardrailResult(allowed=True, reason="pass")

    def check_output(self, answer: str, sources: list[Any]) -> GuardrailResult:
        text = (answer or "").strip()
        if not text:
            return GuardrailResult(
                allowed=False,
                reason="empty_output",
                message="No grounded answer could be generated from the retrieved scheme records.",
            )

        lowered = text.lower()
        if any(phrase in lowered for phrase in KERALA_ONLY_PHRASES) and not sources:
            return GuardrailResult(
                allowed=False,
                reason="kerala_scope_mismatch",
                message="Kerala-only schemes are excluded from NelKural results.",
            )

        return GuardrailResult(allowed=True, reason="pass")
