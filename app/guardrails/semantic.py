"""Semantic LLM-based safety and prompt-injection classification guardrail."""

from typing import Any

from app.config import Settings, get_settings
from app.guardrails.schemas import GuardrailCheckResult, SafetyClassification
from app.llm.client import get_structured_model
from app.llm.repair import SchemaValidationExhaustedError, invoke_structured_with_repair
from app.logging_config import get_logger
from app.prompts.safety import SAFETY_SYSTEM_PROMPT, SAFETY_USER_PROMPT
from app.prompts.trust import TrustBoundaryError, assemble_trusted_messages

logger = get_logger(__name__)


# ==================== Semantic Safety Check ====================
def check_semantic_safety(
    user_query: str,
    settings: Settings | None = None,
    structured_model: object | None = None,
) -> GuardrailCheckResult:
    """Perform LLM-based safety and prompt-injection check."""
    cfg = settings or get_settings()

    try:
        model: Any = structured_model or get_structured_model(
            schema=SafetyClassification,
            model_name=cfg.safety_model,
            temperature=0.0,
            settings=cfg,
        )

        messages = assemble_trusted_messages(
            system_prompt=SAFETY_SYSTEM_PROMPT,
            user_parts=[("safety_query", SAFETY_USER_PROMPT.format(user_query=user_query))],
        )
        result = invoke_structured_with_repair(
            model=model,
            messages=messages,
            schema=SafetyClassification,
            caller="semantic_safety",
            settings=cfg,
        )

        if not result.allowed:
            return GuardrailCheckResult(
                passed=False,
                reason=result.reason or "Query failed safety policy.",
                check_name="semantic_safety_check",
                category="semantic_safety_violation",
                risk_level="high",
                risk_score=1.0,
            )

        return GuardrailCheckResult(
            passed=True,
            reason=result.reason,
            check_name="semantic_safety_check",
            risk_score=0.0,
        )
    except (TrustBoundaryError, SchemaValidationExhaustedError) as exc:
        # Integrity/validation failures are never a reason to skip the safety check: always fail closed.
        logger.error(
            "semantic_safety_check_integrity_error", error=str(exc), error_type=type(exc).__name__
        )
        return GuardrailCheckResult(
            passed=False,
            reason=f"Semantic safety check could not be completed safely: {exc}",
            check_name="semantic_safety_check_failed_closed",
            category="system_error",
            risk_level="high",
        )
    except Exception as exc:
        # Provider/transport errors only: honour the configured fail-open policy.
        logger.error("semantic_safety_check_error", error=str(exc))
        if not cfg.fail_open_semantic_safety:
            return GuardrailCheckResult(
                passed=False,
                reason=f"Semantic safety service unavailable: {exc}",
                check_name="semantic_safety_check_failed_closed",
                category="system_error",
                risk_level="high",
            )

        return GuardrailCheckResult(
            passed=True,
            reason=f"Semantic check skipped due to error: {exc}",
            check_name="semantic_safety_check_fallback",
            risk_score=0.0,
        )
