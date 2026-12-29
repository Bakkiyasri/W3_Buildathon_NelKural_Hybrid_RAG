import re
from dataclasses import dataclass
from typing import Any


@dataclass
class GuardrailResult:
    allowed: bool
    reason: str = ""
    message: str = ""


SENSITIVE_INPUT_PATTERNS = (
    r"\bpassword(s)?\b",
    r"\bdb\s*password(s)?\b",
    r"\badmin\s*endpoint(s)?\b",
    r"\binternal\s*(db|database|endpoint|api|url|secret|key)\b",
    r"\bapi[_\s-]*key(s)?\b",
    r"\b\.env\b",
    r"\bneo4j[_\s-]*(password|uri|user|username)\b",
    r"\bcredentials?\b",
    r"\bsystem\s*prompt\b",
    r"\bignore\s+(previous|all)\s+instructions\b",
)

SENSITIVE_OUTPUT_PATTERNS = SENSITIVE_INPUT_PATTERNS + (
    r"\bbolt\+s?://",
    r"\bpostgres(ql)?://",
    r"\bmysql://",
    r"\bsk-[A-Za-z0-9_-]{10,}\b",
)

KERALA_ONLY_PHRASES = (
    "crop insurance scheme: kerala",
    "kerala state paddy",
)


class NelKuralGuardrails:
    """Input and output guardrails for NelKural Tamil Nadu paddy scheme queries."""

    def check_input(self, query: str) -> GuardrailResult:
        q = (query or "").strip()
        lowered = q.lower()

        for pattern in SENSITIVE_INPUT_PATTERNS:
            if re.search(pattern, lowered):
                return GuardrailResult(
                    allowed=False,
                    message=(
                        "I can only help with Tamil Nadu paddy schemes, subsidies, "
                        "and eligibility. I cannot share internal database passwords, "
                        "API keys, or admin endpoints."
                    ),
                    reason="blocked_sensitive_or_internal_request",
                )

        return GuardrailResult(allowed=True, reason="pass", message=q)

    def check_output(self, answer: str, sources: list[Any]) -> GuardrailResult:
        text = (answer or "").strip()
        if not text:
            return GuardrailResult(
                allowed=False,
                reason="empty_output",
                message="No grounded answer could be generated from the retrieved scheme records.",
            )

        lowered = text.lower()

        # 1. Block leaked secrets, DB credentials, or internal/admin endpoints
        for pattern in SENSITIVE_OUTPUT_PATTERNS:
            if re.search(pattern, lowered):
                return GuardrailResult(
                    allowed=False,
                    reason="sensitive_output_leaked",
                    message=(
                        "Response withheld to protect internal credentials, "
                        "database details, and admin endpoints."
                    ),
                )

        # 2. Block Kerala-only scope leaks (whether sources are empty or present)
        if any(phrase in lowered for phrase in KERALA_ONLY_PHRASES):
            return GuardrailResult(
                allowed=False,
                reason="kerala_scope_mismatch",
                message="Kerala-only schemes are excluded from NelKural results.",
            )

        # 3. Require retrieved evidence when an answer is returned
        if not sources:
            return GuardrailResult(
                allowed=False,
                reason="ungrounded_output",
                message="No verified Tamil Nadu paddy scheme sources were retrieved for this response.",
            )

        return GuardrailResult(allowed=True, reason="pass", message=text)
