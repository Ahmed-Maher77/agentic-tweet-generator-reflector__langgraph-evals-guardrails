"""Central JSONL audit logging for every agent action, guardrail decision, and tool call (S30-P1)."""

from __future__ import annotations

import re
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from app.config import Settings, get_settings

_AUDIT_LOCK = threading.Lock()

_SECRET_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"sk-[a-zA-Z0-9_-]{12,}"),
    re.compile(r"gsk_[a-zA-Z0-9_-]{12,}"),
    re.compile(r"tvly-[a-zA-Z0-9_-]{12,}"),
    re.compile(r"bearer\s+[a-zA-Z0-9_\-\.]{12,}", re.IGNORECASE),
]


def redact_secrets(value: Any) -> Any:
    """Recursively redact API keys and bearer tokens from audit payloads."""
    if isinstance(value, str):
        sanitized = value
        for pattern in _SECRET_PATTERNS:
            sanitized = pattern.sub("[REDACTED_SECRET]", sanitized)
        return sanitized
    if isinstance(value, dict):
        return {str(k): redact_secrets(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_secrets(item) for item in value]
    if isinstance(value, tuple):
        return [redact_secrets(item) for item in value]
    return value


class AuditEvent(BaseModel):
    """Schema for a single central JSONL audit log entry."""

    timestamp: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    session_id: str
    action_type: str
    tool: str
    inputs: dict[str, Any] = Field(default_factory=dict)
    output: Any = None
    status: str = "success"
    metadata: dict[str, Any] = Field(default_factory=dict)


class CentralAuditLogger:
    """Thread-safe central JSONL audit logger."""

    def __init__(self, log_path: str | Path) -> None:
        self.log_path = Path(log_path)

    def log_action(
        self,
        *,
        session_id: str,
        action_type: str,
        tool: str,
        inputs: dict[str, Any] | None = None,
        output: Any = None,
        status: str = "success",
        metadata: dict[str, Any] | None = None,
    ) -> AuditEvent:
        """Redact secrets and append one AuditEvent JSON line to the central log."""
        event = AuditEvent(
            session_id=session_id,
            action_type=action_type,
            tool=tool,
            inputs=redact_secrets(inputs or {}),
            output=redact_secrets(output),
            status=status,
            metadata=redact_secrets(metadata or {}),
        )
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        line = event.model_dump_json()
        with _AUDIT_LOCK, open(self.log_path, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
        return event

    def read_events(self, session_id: str | None = None) -> list[AuditEvent]:
        """Load recorded audit events, optionally filtered by session_id."""
        if not self.log_path.exists():
            return []
        events: list[AuditEvent] = []
        with open(self.log_path, encoding="utf-8") as handle:
            for line in handle:
                stripped = line.strip()
                if not stripped:
                    continue
                event = AuditEvent.model_validate_json(stripped)
                if session_id is None or event.session_id == session_id:
                    events.append(event)
        return events


def record_agent_action(
    *,
    session_id: str,
    action_type: str,
    tool: str,
    inputs: dict[str, Any] | None = None,
    output: Any = None,
    status: str = "success",
    metadata: dict[str, Any] | None = None,
    settings: Settings | None = None,
    log_path: str | Path | None = None,
) -> AuditEvent:
    """Convenience helper to write a single action to the configured central JSONL audit log."""
    if log_path is not None:
        target_path: str | Path = log_path
    elif settings is not None:
        target_path = settings.audit_log_path
    else:
        target_path = get_settings().audit_log_path
    return CentralAuditLogger(target_path).log_action(
        session_id=session_id,
        action_type=action_type,
        tool=tool,
        inputs=inputs,
        output=output,
        status=status,
        metadata=metadata,
    )
