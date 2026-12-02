"""Tests for S30-P1 central JSONL audit logging across agent, tool, and guardrail actions."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

from langchain_core.messages import AIMessage

from app.audit import CentralAuditLogger
from app.config import Settings
from app.graph.state import TweetState
from app.graph.workflow import create_tweet_graph
from app.reflection.schemas import ReviewResult
from app.tools.schemas import SearchResult


class TestCentralAuditLog:
    """Verify every agent action lands in one central JSONL log with required schema fields."""

    def test_full_graph_with_tool_call_logs_all_actions_to_single_jsonl(
        self,
        test_settings: Settings,
    ) -> None:
        audit_path = Path(test_settings.audit_log_path)
        assert not audit_path.exists()

        mock_writer_llm = MagicMock()
        mock_writer_tools = MagicMock()
        mock_writer_llm.bind_tools.return_value = mock_writer_tools
        mock_writer_tools.invoke.side_effect = [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_web",
                        "args": {"query": "Python 3.13 free-threaded"},
                        "id": "call_audit_1",
                    }
                ],
            ),
            AIMessage(content="Python 3.13 adds experimental free-threaded mode and a JIT compiler!"),
        ]

        mock_reviewer_llm = MagicMock()
        mock_reviewer_llm.invoke.return_value = ReviewResult(
            decision="PASS",
            relevance=0.92,
            clarity=0.90,
            professionalism=0.90,
            engagement=0.85,
            requirement_adherence=0.92,
            issues=[],
            feedback="Solid post.",
        )

        fake_search = [
            SearchResult(
                title="Python 3.13 Release",
                url="https://docs.python.org/3.13",
                snippet="Free-threaded CPython PEP 703 and JIT compiler.",
            )
        ]

        graph = create_tweet_graph(
            settings=test_settings,
            writer_llm=mock_writer_llm,
            reviewer_model=mock_reviewer_llm,
        )

        session_id = "sess-audit-001"
        state: TweetState = {
            "session_id": session_id,
            "user_query": "Share Python 3.13 highlights",
            "max_attempts": 3,
            "reflection_enabled": True,
            "search_enabled": True,
        }

        with patch("app.agents.writer.execute_web_search", return_value=(fake_search, "tavily")):
            final_state = graph.invoke(state)

        assert final_state["final_status"] == "SUCCESS"
        assert audit_path.exists()

        lines = audit_path.read_text(encoding="utf-8").strip().splitlines()
        assert len(lines) == 5

        records = [json.loads(line) for line in lines]
        for rec in records:
            assert rec["session_id"] == session_id
            assert rec["tool"]
            assert isinstance(rec["inputs"], dict)
            assert "output" in rec
            # Verify valid ISO-8601 timestamp
            datetime.fromisoformat(rec["timestamp"])

        tools_logged = [rec["tool"] for rec in records]
        assert tools_logged == [
            "input_guardrails",
            "search_web",
            "writer_agent",
            "reflection_reviewer",
            "output_guardrails",
        ]

    def test_audit_logger_redacts_secrets(self, tmp_path: Path) -> None:
        audit_file = tmp_path / "central_audit.jsonl"
        audit_logger = CentralAuditLogger(audit_file)
        audit_logger.log_action(
            session_id="sess-redact",
            action_type="tool_call",
            tool="search_web",
            inputs={"query": "Bearer supersecretbearertoken12345"},
            output={"raw": "leaked sk-abcdefghijklmnop12345 and gsk_abcdefghijklmnop12345"},
            status="success",
        )

        raw_text = audit_file.read_text(encoding="utf-8")
        assert "supersecretbearertoken12345" not in raw_text
        assert "sk-abcdefghijklmnop12345" not in raw_text
        assert "gsk_abcdefghijklmnop12345" not in raw_text
        assert "[REDACTED_SECRET]" in raw_text

        events = audit_logger.read_events(session_id="sess-redact")
        assert len(events) == 1
        assert events[0].tool == "search_web"
