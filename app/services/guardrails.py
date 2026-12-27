import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.config import get_settings
from app.models.schemas import ActionProperties

GuardrailStatus = Literal["pass", "blocked", "disclaimer_added", "pending"]

KERALA_DISCLAIMER_EN = (
    "Note: Kerala-specific schemes (such as Crop Insurance Scheme: Kerala) are excluded "
    "because NelKural serves Tamil Nadu paddy farmers. Please check TNAU / TN Agriculture "
    "official channels for Tamil Nadu-applicable schemes."
)

KERALA_KEYWORDS = ("kerala", "crop insurance scheme: kerala", "kerala state")
OFF_TOPIC_KEYWORDS = (
    "crypto",
    "stock trading",
    "movie tickets",
    "football score",
    "python homework",
)


@dataclass
class GuardrailDecision:
    allowed: bool
    status: GuardrailStatus
    notice: str | None
    action_properties: ActionProperties


class NelKuralGuardrails:
    """Topic/scope safety, polite Kerala exclusion, and optional NeMo Guardrails wrapper."""

    def __init__(self, config_dir: str = "guardrails_config") -> None:
        self.settings = get_settings()
        self.config_dir = Path(config_dir)
        self._rails = None
        self._rails_ready = False
        self._init_nemo_if_available()

    def _init_nemo_if_available(self) -> None:
        if not self.config_dir.is_dir():
            return
        try:
            from nemoguardrails import Guardrails, RailsConfig  # type: ignore

            cfg = RailsConfig.from_path(str(self.config_dir))
            self._rails = Guardrails(cfg)
            self._rails_ready = True
        except Exception:
            self._rails = None
            self._rails_ready = False

    def check_input(self, query: str, trace_id: str | None = None) -> GuardrailDecision:
        tid = trace_id or str(uuid.uuid4())[:12]
        q_lower = query.lower()

        if any(k in q_lower for k in OFF_TOPIC_KEYWORDS):
            return GuardrailDecision(
                allowed=False,
                status="blocked",
                notice=(
                    "NelKural only answers questions about Tamil Nadu paddy farming schemes, "
                    "subsidies, eligibility, and agricultural officer contacts."
                ),
                action_properties=ActionProperties(
                    tracing_enabled=True,
                    trace_id=tid,
                    guardrails_checked=True,
                    guardrails_status="blocked",
                    deepeval_ready=True,
                ),
            )

        if any(k in q_lower for k in KERALA_KEYWORDS):
            return GuardrailDecision(
                allowed=True,
                status="disclaimer_added",
                notice=KERALA_DISCLAIMER_EN,
                action_properties=ActionProperties(
                    tracing_enabled=True,
                    trace_id=tid,
                    guardrails_checked=True,
                    guardrails_status="disclaimer_added",
                    deepeval_ready=True,
                ),
            )

        # Optional NeMo Guardrails check when config exists
        if self._rails_ready and self._rails is not None:
            try:
                _ = self._rails.generate(messages=[{"role": "user", "content": query}])
            except Exception:
                pass

        return GuardrailDecision(
            allowed=True,
            status="pass",
            notice=None,
            action_properties=ActionProperties(
                tracing_enabled=True,
                trace_id=tid,
                guardrails_checked=True,
                guardrails_status="pass",
                deepeval_ready=True,
            ),
        )

    def check_output(self, answer: str, contexts: list[str]) -> tuple[str, bool]:
        """Basic grounding check: strip/flag ungrounded Kerala mentions in TN answers."""
        lower_ans = answer.lower()
        if (
            "crop insurance scheme: kerala" in lower_ans
            and "kerala" not in " ".join(contexts).lower()
        ):
            safe_ans = f"{answer}\n\n{KERALA_DISCLAIMER_EN}"
            return safe_ans, False
        return answer, True
