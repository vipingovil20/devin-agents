"""
tests/test_pipeline.py
════════════════════════════════════════════════════════════════
End-to-end tests for the Devin AI 6-Agent Pipeline
Run with: pytest tests/ -v
════════════════════════════════════════════════════════════════
"""

import json
import os
import sys
import pytest
from unittest.mock import patch, MagicMock
from datetime import datetime

# Make sure imports resolve from project root
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.pipeline_context import PipelineContext

# ── Fixtures ─────────────────────────────────────────────────────────────── #

MOCK_EMAIL = {
    "uid": "test-001",
    "message_id": "<test@mock>",
    "subject": "ERROR ALERT: PaymentService - Database ConnectionTimeout in Production",
    "sender": "monitoring@company.com",
    "received_at": "2025-01-15T14:30:00Z",
    "raw_headers": {},
    "body": """
Service    : payment-service
Environment: production
Host       : prod-pod-payment-7d9f8c
Region     : us-east-1
Trace-ID   : 4bf92f3577b34da6a3ce929d0e0e4736
Timestamp  : 2025-01-15T14:30:00Z
Severity   : CRITICAL
Error Type : DatabaseConnectionTimeout
Error Code : 503
Message    : Connection to PostgreSQL pool timed out after 30000ms.
Log Path   : /var/log/payment-service/payment.log
""".strip(),
}

MOCK_METADATA = {
    "service": "payment-service",
    "environment": "production",
    "error_type": "DatabaseConnectionTimeout",
    "error_code": "503",
    "error_message": "Connection to PostgreSQL pool timed out after 30000ms",
    "timestamp": "2025-01-15T14:30:00Z",
    "severity": "CRITICAL",
    "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736",
    "host": "prod-pod-payment-7d9f8c",
    "region": "us-east-1",
    "namespace": "payments",
    "tags": ["db", "timeout"],
    "log_path": "/var/log/payment-service/payment.log",
    "repo": "payment-service",
    "branch": "main",
}

MOCK_ANALYSIS = {
    "root_cause": "PostgreSQL connection pool exhausted due to long-running queries.",
    "root_cause_detail": "Pool of 50 connections fully utilized; 847 requests queued.",
    "affected_components": ["payment-service", "postgresql"],
    "error_pattern": "database_timeout",
    "error_category": "Infrastructure",
    "severity_rating": 9,
    "confidence_score": 0.92,
    "contributing_factors": ["high traffic", "slow queries"],
    "timeline_summary": "Pool exhausted at 14:30; timeouts cascaded across payment endpoints.",
    "first_error_timestamp": "2025-01-15T14:28:00Z",
    "blast_radius": "All payment transactions failing.",
    "reproduction_steps": ["Saturate DB connections", "Issue concurrent requests"],
    "needs_code_investigation": True,
}

MOCK_CODE = {
    "files_identified": ["services/payment/db.py"],
    "probable_bug_location": "services/payment/db.py:get_connection:87",
    "function_name": "get_connection",
    "line_range": "80-95",
    "code_snippet": "raise ConnectionTimeout(f'Pool exhausted after {timeout}ms')",
    "bug_description": "No connection timeout guard; pool never releases under high load.",
    "suggested_fix": "Add max_overflow=10 and pool_timeout=5 to SQLAlchemy engine config.",
    "fix_complexity": "simple",
    "risk_of_fix": "low",
    "unit_test_suggestion": "Test pool behavior under concurrent load with mock DB.",
    "related_pr_or_commit": "",
}

MOCK_RECOMMENDATION = {
    "summary": "Critical DB timeout in payment-service. Pool exhausted — immediate action required.",
    "is_new_error": False,
    "previous_occurrences": 2,
    "priority": "P1",
    "action_items": ["Kill long-running queries", "Increase pool size", "Add PgBouncer"],
    "immediate_actions": ["Kill stale DB connections", "Restart payment-service pod"],
    "long_term_fixes": ["Add PgBouncer", "Set query timeouts"],
    "recommended_owner": "Platform Team",
    "estimated_fix_time": "30-60 minutes",
    "escalation_needed": True,
    "escalate_to": "Engineering Manager",
    "monitoring_checks": ["DB connection count", "Payment success rate"],
    "communication_notes": "Payments are failing. ETA for resolution: 30-60 min.",
}


# ── Helper ────────────────────────────────────────────────────────────────── #

def make_ctx(**kwargs) -> PipelineContext:
    ctx = PipelineContext(pipeline_id="test-pipe-001")
    for k, v in kwargs.items():
        setattr(ctx, k, v)
    return ctx


# ══════════════════════════════════════════════════════════════════════════ #
#  Agent 1 Tests                                                             #
# ══════════════════════════════════════════════════════════════════════════ #

class TestAgent1EmailReader:
    def test_run_populates_raw_email(self):
        """Agent 1 should populate ctx.raw_email when email found."""
        from agents.agent1_email_reader import Agent1EmailReader

        agent = Agent1EmailReader()
        ctx = PipelineContext(pipeline_id="test-001")

        with patch.object(agent, "_fetch_latest_alert_email", return_value=MOCK_EMAIL):
            result = agent.run(ctx)

        assert result.raw_email["subject"] == MOCK_EMAIL["subject"]
        assert result.raw_email["sender"] == MOCK_EMAIL["sender"]
        assert result.current_agent == 1

    def test_run_no_email_adds_error(self):
        """Agent 1 should add an error when no email found."""
        from agents.agent1_email_reader import Agent1EmailReader

        agent = Agent1EmailReader()
        ctx = PipelineContext(pipeline_id="test-001")

        with patch.object(agent, "_fetch_latest_alert_email", return_value=None):
            result = agent.run(ctx)

        assert len(result.errors) == 1
        assert "Agent 1" in result.errors[0]

    def test_decode_header(self):
        from agents.agent1_email_reader import Agent1EmailReader
        assert Agent1EmailReader._decode_header("Hello World") == "Hello World"


# ══════════════════════════════════════════════════════════════════════════ #
#  Agent 2 Tests                                                             #
# ══════════════════════════════════════════════════════════════════════════ #

class TestAgent2MetadataParser:
    def test_run_populates_parsed_metadata(self):
        from agents.agent2_metadata_parser import Agent2MetadataParser

        agent = Agent2MetadataParser()
        ctx = make_ctx(raw_email=MOCK_EMAIL)

        with patch("agents.agent2_metadata_parser.ask_llm", return_value=MOCK_METADATA):
            with patch.object(agent, "_persist_metadata"):
                result = agent.run(ctx)

        assert result.parsed_metadata["service"] == "payment-service"
        assert result.parsed_metadata["severity"] == "CRITICAL"
        assert result.current_agent == 2

    def test_run_with_empty_email_adds_error(self):
        from agents.agent2_metadata_parser import Agent2MetadataParser

        agent = Agent2MetadataParser()
        ctx = PipelineContext(pipeline_id="test-002")  # no raw_email

        result = agent.run(ctx)
        assert any("Agent 2" in e for e in result.errors)

    def test_regex_fallbacks_extract_trace_id(self):
        from agents.agent2_metadata_parser import Agent2MetadataParser

        meta = {"service": "test", "trace_id": ""}
        text = "trace_id: abc123def456"
        result = Agent2MetadataParser._regex_fallbacks(meta, text)
        assert result["trace_id"] == "abc123def456"


# ══════════════════════════════════════════════════════════════════════════ #
#  Agent 3 Tests                                                             #
# ══════════════════════════════════════════════════════════════════════════ #

class TestAgent3LogRetriever:
    def test_run_returns_logs(self):
        from agents.agent3_log_retriever import Agent3LogRetriever

        agent = Agent3LogRetriever()
        ctx = make_ctx(parsed_metadata=MOCK_METADATA)

        with patch.object(agent, "_from_local", return_value=[
            {"source_file": "payment.log", "line_no": 1, "timestamp": "", "level": "ERROR",
             "message": "Connection timeout"}
        ]):
            result = agent.run(ctx)

        assert len(result.retrieved_logs) == 1
        assert result.retrieved_logs[0]["level"] == "ERROR"
        assert result.current_agent == 3

    def test_generate_sample_logs(self):
        from agents.agent3_log_retriever import Agent3LogRetriever

        logs = Agent3LogRetriever._generate_sample_logs(MOCK_METADATA)
        assert len(logs) > 0
        assert any(l["level"] == "ERROR" for l in logs)


# ══════════════════════════════════════════════════════════════════════════ #
#  Agent 4 Tests                                                             #
# ══════════════════════════════════════════════════════════════════════════ #

class TestAgent4ErrorAnalyser:
    def test_run_populates_error_analysis(self):
        from agents.agent4_error_analyser import Agent4ErrorAnalyser

        agent = Agent4ErrorAnalyser()
        ctx = make_ctx(
            parsed_metadata=MOCK_METADATA,
            retrieved_logs=[{"level": "ERROR", "message": "timeout", "timestamp": "", "source_file": "x.log", "line_no": 1}],
        )

        with patch("agents.agent4_error_analyser.ask_llm", return_value=MOCK_ANALYSIS):
            result = agent.run(ctx)

        assert result.error_analysis["error_pattern"] == "database_timeout"
        assert result.error_analysis["severity_rating"] == 9
        assert result.current_agent == 4

    def test_run_with_no_data_adds_error(self):
        from agents.agent4_error_analyser import Agent4ErrorAnalyser

        agent = Agent4ErrorAnalyser()
        ctx = PipelineContext(pipeline_id="test-004")

        result = agent.run(ctx)
        assert any("Agent 4" in e for e in result.errors)


# ══════════════════════════════════════════════════════════════════════════ #
#  Agent 5 Tests                                                             #
# ══════════════════════════════════════════════════════════════════════════ #

class TestAgent5CodeInvestigator:
    def test_run_skips_when_no_code_investigation_needed(self):
        from agents.agent5_code_investigator import Agent5CodeInvestigator

        agent = Agent5CodeInvestigator()
        analysis = {**MOCK_ANALYSIS, "needs_code_investigation": False}
        ctx = make_ctx(error_analysis=analysis, parsed_metadata=MOCK_METADATA)

        result = agent.run(ctx)
        assert "skipped" in result.code_investigation["bug_description"].lower()
        assert result.current_agent == 5

    def test_run_populates_code_investigation(self):
        from agents.agent5_code_investigator import Agent5CodeInvestigator

        agent = Agent5CodeInvestigator()
        ctx = make_ctx(error_analysis=MOCK_ANALYSIS, parsed_metadata=MOCK_METADATA)

        with patch.object(agent, "_identify_relevant_files", return_value=["*.py"]):
            with patch.object(agent, "_load_code_snippets", return_value={"db.py": "# code"}):
                with patch("agents.agent5_code_investigator.ask_llm", return_value=MOCK_CODE):
                    result = agent.run(ctx)

        assert result.code_investigation["function_name"] == "get_connection"
        assert result.current_agent == 5


# ══════════════════════════════════════════════════════════════════════════ #
#  Agent 6 Tests                                                             #
# ══════════════════════════════════════════════════════════════════════════ #

class TestAgent6KBRecommender:
    def test_run_completes_pipeline(self):
        from agents.agent6_kb_recommender import Agent6KBRecommender

        agent = Agent6KBRecommender()
        ctx = make_ctx(
            parsed_metadata=MOCK_METADATA,
            error_analysis=MOCK_ANALYSIS,
            code_investigation=MOCK_CODE,
        )

        with patch.object(agent, "_load_kb_articles", return_value=[]):
            with patch.object(agent, "_match_kb", return_value=[]):
                with patch.object(agent, "_check_occurrence_history", return_value=(True, [])):
                    with patch.object(agent, "_generate_recommendation", return_value=MOCK_RECOMMENDATION):
                        with patch.object(agent, "_record_occurrence"):
                            with patch.object(agent, "_notify_all", return_value={"email": True, "slack": True, "teams": True}):
                                result = agent.run(ctx)

        assert result.completed is True
        assert result.recommendation["priority"] == "P1"
        assert result.notification_results["email"] is True

    def test_build_report_text(self):
        from agents.agent6_kb_recommender import Agent6KBRecommender

        agent = Agent6KBRecommender()
        ctx = make_ctx(
            parsed_metadata=MOCK_METADATA,
            error_analysis=MOCK_ANALYSIS,
            code_investigation=MOCK_CODE,
        )
        report = agent._build_report_text(ctx, MOCK_RECOMMENDATION)

        assert "payment-service" in report
        assert "IMMEDIATE ACTIONS" in report
        assert "P1" in report


# ══════════════════════════════════════════════════════════════════════════ #
#  End-to-end Pipeline Test                                                  #
# ══════════════════════════════════════════════════════════════════════════ #

class TestPipelineOrchestrator:
    def test_full_pipeline_with_mock_email(self):
        """Full E2E test: inject mock email, mock all LLM calls."""
        from agents.pipeline_orchestrator import PipelineOrchestrator
        from agents import agent2_metadata_parser, agent4_error_analyser
        from agents import agent5_code_investigator, agent6_kb_recommender

        orchestrator = PipelineOrchestrator()

        with patch("agents.agent2_metadata_parser.ask_llm", return_value=MOCK_METADATA):
            with patch("agents.agent4_error_analyser.ask_llm", return_value=MOCK_ANALYSIS):
                with patch("agents.agent5_code_investigator.ask_llm", return_value=MOCK_CODE):
                    with patch("agents.agent6_kb_recommender.ask_llm", side_effect=[
                        [],              # KB match call
                        MOCK_RECOMMENDATION,  # recommendation call
                    ]):
                        # Mock notifications
                        from agents.agent6_kb_recommender import Agent6KBRecommender
                        with patch.object(Agent6KBRecommender, "_notify_all",
                                          return_value={"email": True, "slack": False, "teams": False}):
                            ctx = orchestrator.run(initial_email=MOCK_EMAIL)

        assert ctx.pipeline_id.startswith("pipe-")
        assert ctx.parsed_metadata["service"] == "payment-service"
        assert ctx.error_analysis["error_pattern"] == "database_timeout"
        assert ctx.code_investigation["function_name"] == "get_connection"
        assert ctx.completed is True

    def test_pipeline_continues_on_agent_error(self):
        """Pipeline should continue even if one agent crashes."""
        from agents.pipeline_orchestrator import PipelineOrchestrator
        from agents.agent2_metadata_parser import Agent2MetadataParser

        orchestrator = PipelineOrchestrator()

        with patch.object(Agent2MetadataParser, "run", side_effect=Exception("Simulated crash")):
            ctx = orchestrator.run(initial_email=MOCK_EMAIL)

        # Agent 2 crashed but pipeline continued
        assert any("Agent 2" in e or "Unhandled" in e for e in ctx.errors)


# ══════════════════════════════════════════════════════════════════════════ #
#  Flask API Tests                                                           #
# ══════════════════════════════════════════════════════════════════════════ #

class TestFlaskAPI:
    @pytest.fixture
    def client(self):
        from app import app
        app.config["TESTING"] = True
        with app.test_client() as client:
            yield client

    def test_health_endpoint(self, client):
        resp = client.get("/api/health")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["status"] == "ok"
        assert data["agents"] == 6

    def test_run_test_endpoint(self, client):
        """POST /api/pipeline/run-test should trigger pipeline and return result."""
        from agents.pipeline_orchestrator import PipelineOrchestrator

        mock_ctx = PipelineContext(
            pipeline_id="flask-test-001",
            parsed_metadata=MOCK_METADATA,
            error_analysis=MOCK_ANALYSIS,
            code_investigation=MOCK_CODE,
            recommendation=MOCK_RECOMMENDATION,
            notification_results={"email": True, "slack": False, "teams": False},
            completed=True,
        )

        with patch.object(PipelineOrchestrator, "run", return_value=mock_ctx):
            resp = client.post(
                "/api/pipeline/run-test",
                json={"email": MOCK_EMAIL},
                content_type="application/json",
            )

        assert resp.status_code == 200
        data = resp.get_json()
        assert data["completed"] is True
        assert data["service"] == "payment-service"

    def test_pipeline_list_endpoint(self, client):
        resp = client.get("/api/pipeline/list")
        assert resp.status_code == 200
        data = resp.get_json()
        assert "pipelines" in data

    def test_kb_list_endpoint(self, client):
        resp = client.get("/api/kb/list")
        assert resp.status_code == 200
        data = resp.get_json()
        assert "articles" in data

    def test_webhook_alert_endpoint(self, client):
        resp = client.post(
            "/api/webhook/alert",
            json={"title": "ERROR ALERT: service-x crashed", "source": "datadog"},
            content_type="application/json",
        )
        assert resp.status_code == 202
