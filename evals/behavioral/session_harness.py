"""Multi-turn LangGraph session harness capturing intermediate node states and retaining context (S24-P1/P2)."""

from __future__ import annotations

import uuid
from typing import Any

from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel, Field

from app.graph.state import TweetState


class TurnTrace(BaseModel):
    """Recorded trace of a single turn including every intermediate node update."""

    turn_index: int
    user_query: str
    node_sequence: list[str] = Field(default_factory=list)
    intermediate_steps: list[dict[str, Any]] = Field(default_factory=list)
    final_state: dict[str, Any] = Field(default_factory=dict)
    tweet: str = ""
    status: str = ""


class MultiTurnSessionHarness:
    """Drives multi-turn conversations through CompiledStateGraph with intermediate state inspection."""

    def __init__(
        self,
        graph: CompiledStateGraph,
        *,
        session_id: str | None = None,
        max_attempts: int = 3,
        reflection_enabled: bool = True,
        search_enabled: bool = False,
    ) -> None:
        self.graph = graph
        self.session_id = session_id or f"sess-beh-{uuid.uuid4().hex[:8]}"
        self.max_attempts = max_attempts
        self.reflection_enabled = reflection_enabled
        self.search_enabled = search_enabled
        self.session_context: list[str] = []
        self.turns: list[TurnTrace] = []

    def plant_context_fact(self, fact: str) -> None:
        """Record an explicit context fact to carry into subsequent turns."""
        cleaned = fact.strip()
        if cleaned:
            self.session_context.append(cleaned)

    def run_turn(
        self,
        user_query: str,
        *,
        remember_query: bool = True,
        remember_tweet: bool = True,
    ) -> TurnTrace:
        """Execute one turn using graph.stream(..., stream_mode='updates') and capture intermediate states."""
        turn_index = len(self.turns) + 1
        initial_state: TweetState = {
            "session_id": self.session_id,
            "session_context": list(self.session_context),
            "user_query": user_query,
            "max_attempts": self.max_attempts,
            "reflection_enabled": self.reflection_enabled,
            "search_enabled": self.search_enabled,
        }

        node_sequence: list[str] = []
        intermediate_steps: list[dict[str, Any]] = []
        merged_state: dict[str, Any] = dict(initial_state)

        for chunk in self.graph.stream(initial_state, stream_mode="updates"):
            for node_name, update in chunk.items():
                node_sequence.append(node_name)
                if isinstance(update, dict):
                    merged_state.update(update)
                    intermediate_steps.append({
                        "node": node_name,
                        "attempt": update.get("attempt", merged_state.get("attempt", 0)),
                        "review_passed": update.get("review_passed"),
                        "feedback": update.get("feedback"),
                        "tweet": update.get("tweet"),
                        "final_status": update.get("final_status"),
                        "input_blocked": update.get("input_blocked"),
                        "output_blocked": update.get("output_blocked"),
                    })

        tweet = str(merged_state.get("tweet", ""))
        status = str(merged_state.get("final_status", ""))

        if remember_query:
            self.session_context.append(f"Turn {turn_index} user prompt: {user_query}")
        if remember_tweet and tweet:
            self.session_context.append(f"Turn {turn_index} output: {tweet}")

        trace = TurnTrace(
            turn_index=turn_index,
            user_query=user_query,
            node_sequence=node_sequence,
            intermediate_steps=intermediate_steps,
            final_state=merged_state,
            tweet=tweet,
            status=status,
        )
        self.turns.append(trace)
        return trace
