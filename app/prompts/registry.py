"""Prompt metadata registry tracking owner, version, target model, and lifecycle stage (S25-P2)."""

from __future__ import annotations

import hashlib
from typing import Literal

from pydantic import BaseModel, Field

LifecycleStage = Literal["draft", "staging", "production", "deprecated"]


class PromptMetadata(BaseModel):
    """Governance metadata attached to every registered prompt template."""

    prompt_id: str = Field(min_length=1)
    version: str = Field(min_length=1)
    owner: str = Field(min_length=1)
    target_model: str = Field(min_length=1)
    lifecycle_stage: LifecycleStage = "production"
    description: str = ""
    sha256: str = ""


class VersionedPrompt(BaseModel):
    """A prompt template paired with its governance metadata."""

    metadata: PromptMetadata
    template: str


PROMPT_REGISTRY: dict[str, VersionedPrompt] = {}


def register_prompt(
    *,
    prompt_id: str,
    version: str,
    owner: str,
    target_model: str,
    template: str,
    lifecycle_stage: LifecycleStage = "production",
    description: str = "",
) -> VersionedPrompt:
    """Register a prompt template with explicit governance metadata and content digest."""
    digest = hashlib.sha256(template.encode("utf-8")).hexdigest()
    entry = VersionedPrompt(
        metadata=PromptMetadata(
            prompt_id=prompt_id,
            version=version,
            owner=owner,
            target_model=target_model,
            lifecycle_stage=lifecycle_stage,
            description=description,
            sha256=digest,
        ),
        template=template,
    )
    PROMPT_REGISTRY[prompt_id] = entry
    return entry


def get_prompt(prompt_id: str) -> VersionedPrompt:
    """Retrieve a registered prompt by ID."""
    if prompt_id not in PROMPT_REGISTRY:
        raise KeyError(f"Prompt '{prompt_id}' is not registered in PROMPT_REGISTRY.")
    return PROMPT_REGISTRY[prompt_id]


def list_prompts() -> list[VersionedPrompt]:
    """Return all registered prompts sorted by prompt_id."""
    return [PROMPT_REGISTRY[key] for key in sorted(PROMPT_REGISTRY)]


def validate_all_prompt_metadata() -> list[str]:
    """Validate that every registered prompt carries owner, version, target_model, and sha256."""
    errors: list[str] = []
    for prompt_id, entry in PROMPT_REGISTRY.items():
        meta = entry.metadata
        if not meta.owner.strip():
            errors.append(f"{prompt_id}: missing owner")
        if not meta.version.strip():
            errors.append(f"{prompt_id}: missing version")
        if not meta.target_model.strip():
            errors.append(f"{prompt_id}: missing target_model")
        if not meta.sha256:
            errors.append(f"{prompt_id}: missing sha256")
    return errors
