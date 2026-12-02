"""Structured output schema repair loop with exponential backoff and JSONL violation logging."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from pydantic import BaseModel, ValidationError

from app.config import Settings, get_settings
from app.logging_config import get_logger

logger = get_logger(__name__)

T = TypeVar("T", bound=BaseModel)

_VIOLATION_LOG_LOCK = threading.Lock()



class StructuredOutputError(ValueError):
    """Raised when a model response cannot be coerced into the target schema (None, unparsable, unsupported)."""


# Only genuine schema/parse failures are retried; provider/config ValueError/TypeError propagate.
_SCHEMA_ERRORS = (
    ValidationError,
    OutputParserException,
    json.JSONDecodeError,
    StructuredOutputError,
)


class SchemaValidationExhaustedError(RuntimeError):
    """Raised when structured output validation fails after all repair attempts."""

    def __init__(
        self,
        schema_name: str,
        attempts: int,
        last_error: str,
        last_raw_output: str,
    ) -> None:
        self.schema_name = schema_name
        self.attempts = attempts
        self.last_error = last_error
        self.last_raw_output = last_raw_output
        super().__init__(
            f"Structured output validation for {schema_name} failed after {attempts} attempts: {last_error}"
        )


def _serialize_failed_output(raw: Any) -> str:
    """Convert a failed model output into a readable string representation."""
    if raw is None:
        return "<None>"
    if isinstance(raw, str):
        return raw
    if isinstance(raw, BaseModel):
        return raw.model_dump_json()
    if isinstance(raw, dict):
        try:
            return json.dumps(raw, default=str)
        except Exception:
            return str(raw)
    content = getattr(raw, "content", None)
    if content is not None:
        return str(content)
    return str(raw)


def _coerce_to_schema(raw: Any, schema: type[T]) -> tuple[T, str]:
    """Validate/parse raw output into the target Pydantic schema or raise a schema error."""
    if isinstance(raw, schema):
        return raw, raw.model_dump_json()

    if raw is None:
        raise StructuredOutputError(f"Model returned None instead of {schema.__name__}")

    if isinstance(raw, dict):
        if "parsed" in raw and "parsing_error" in raw:
            if raw["parsing_error"] is not None:
                raw_msg = _serialize_failed_output(raw.get("raw"))
                raise StructuredOutputError(f"{raw['parsing_error']} | raw={raw_msg}")
            parsed = raw["parsed"]
            if isinstance(parsed, schema):
                return parsed, parsed.model_dump_json()
            if parsed is None:
                raise StructuredOutputError("Parsed output was None")
            return schema.model_validate(parsed), _serialize_failed_output(parsed)
        return schema.model_validate(raw), _serialize_failed_output(raw)

    if isinstance(raw, str):
        return schema.model_validate_json(raw), raw

    content = getattr(raw, "content", None)
    if isinstance(content, str):
        return schema.model_validate_json(content), content

    if isinstance(raw, BaseModel):
        return schema.model_validate(raw.model_dump()), raw.model_dump_json()

    raise StructuredOutputError(f"Unsupported structured output type: {type(raw).__name__}")


def log_schema_violation(
    log_path: str | Path,
    *,
    schema_name: str,
    caller: str,
    attempt: int,
    max_attempts: int,
    error_type: str,
    error_message: str,
    failed_output: str,
) -> dict[str, Any]:
    """Append a structured schema violation record to a JSONL file."""
    path = Path(log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    record: dict[str, Any] = {
        "timestamp": datetime.now(UTC).isoformat(),
        "schema_name": schema_name,
        "caller": caller,
        "attempt": attempt,
        "max_attempts": max_attempts,
        "error_type": error_type,
        "error_message": error_message,
        "failed_output": failed_output[:2000],
    }
    line = json.dumps(record, ensure_ascii=False)
    with _VIOLATION_LOG_LOCK, open(path, "a", encoding="utf-8") as handle:
        handle.write(line + "\n")
    return record


def build_repair_prompt(
    schema: type[BaseModel],
    failed_output: str,
    validation_error: str,
) -> str:
    """Construct a targeted repair prompt containing the validation error, failed output, and schema."""
    schema_json = json.dumps(schema.model_json_schema(), indent=2)
    return (
        "Your previous structured output failed schema validation.\n\n"
        f"<validation_error>\n{validation_error}\n</validation_error>\n\n"
        f"<failed_output>\n{failed_output}\n</failed_output>\n\n"
        f"<target_schema name=\"{schema.__name__}\">\n{schema_json}\n</target_schema>\n\n"
        "Repair the output so it strictly conforms to the target JSON schema and all field constraints. "
        "Return ONLY the corrected structured output."
    )


def invoke_structured_with_repair(
    model: Any,
    messages: Sequence[BaseMessage] | list[Any],
    schema: type[T],
    *,
    caller: str,
    max_attempts: int | None = None,
    backoff_base_sec: float | None = None,
    backoff_max_sec: float | None = None,
    log_path: str | Path | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    settings: Settings | None = None,
) -> T:
    """Invoke a structured-output model with validation repair, exponential backoff, and JSONL logging.

    Only schema/parsing failures trigger repair retries; transport or runtime provider exceptions
    propagate immediately so upstream fail-open / fallback policies remain intact.
    """
    cfg = settings or get_settings()
    attempts_limit = max_attempts if max_attempts is not None else cfg.structured_output_max_retries
    base_delay = backoff_base_sec if backoff_base_sec is not None else cfg.structured_output_backoff_base_sec
    max_delay = backoff_max_sec if backoff_max_sec is not None else cfg.structured_output_backoff_max_sec
    violation_path = log_path if log_path is not None else cfg.schema_violation_log_path

    current_messages: list[Any] = list(messages)
    last_error = ""
    last_raw_output = ""

    for attempt in range(1, attempts_limit + 1):
        raw_response: Any = None
        has_raw = False
        try:
            raw_response = model.invoke(current_messages)
            has_raw = True
            validated, _ = _coerce_to_schema(raw_response, schema)
            if attempt > 1:
                logger.info(
                    "structured_output_repaired",
                    caller=caller,
                    schema=schema.__name__,
                    attempt=attempt,
                )
            return validated
        except _SCHEMA_ERRORS as exc:
            last_error = str(exc)
            if has_raw:
                last_raw_output = _serialize_failed_output(raw_response)
            else:
                extracted = getattr(exc, "llm_output", None) or getattr(exc, "raw_output", None)
                last_raw_output = str(extracted) if extracted is not None else f"<exception: {last_error}>"

            logger.warning(
                "structured_output_schema_violation",
                caller=caller,
                schema=schema.__name__,
                attempt=attempt,
                max_attempts=attempts_limit,
                error=last_error,
            )
            log_schema_violation(
                violation_path,
                schema_name=schema.__name__,
                caller=caller,
                attempt=attempt,
                max_attempts=attempts_limit,
                error_type=type(exc).__name__,
                error_message=last_error,
                failed_output=last_raw_output,
            )

            if attempt < attempts_limit:
                delay = min(max_delay, base_delay * (2 ** (attempt - 1)))
                if delay > 0:
                    sleep_fn(delay)
                current_messages.append(AIMessage(content=last_raw_output))
                current_messages.append(
                    HumanMessage(content=build_repair_prompt(schema, last_raw_output, last_error))
                )

    raise SchemaValidationExhaustedError(
        schema_name=schema.__name__,
        attempts=attempts_limit,
        last_error=last_error,
        last_raw_output=last_raw_output,
    )
