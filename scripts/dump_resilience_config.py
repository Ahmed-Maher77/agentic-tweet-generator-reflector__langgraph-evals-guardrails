"""Dump active provider, retry, backoff, timeout, and fallback settings from real app config."""

from __future__ import annotations

import json
import os

from app.config import Settings
from app.llm.client import get_resilience_config_summary


def main() -> None:
    has_real_key = any(
        bool(os.environ.get(k)) for k in ("OPENAI_API_KEY", "GROQ_API_KEY", "COHERE_API_KEY")
    )
    if has_real_key:
        cfg = Settings()  # type: ignore[call-arg]
    else:
        # Construct Settings with default field values when no live API key is present in .env
        cfg = Settings(_env_file=None, openai_api_key="sk-config-inspection-placeholder")  # type: ignore[arg-type]

    summary = get_resilience_config_summary(cfg)
    summary["env_has_live_key"] = has_real_key
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
