"""
agents/pipeline_orchestrator.py
════════════════════════════════════════════════════════════════
Pipeline Orchestrator
════════════════════════════════════════════════════════════════
Manages sequential execution of all 6 agents.
Handles retries, timeouts, and state persistence.
════════════════════════════════════════════════════════════════
"""

from __future__ import annotations
import uuid
import json
import os
from datetime import datetime
from typing import Any, Dict, Optional

from config.settings import config
from utils.logger import get_logger
from utils.pipeline_context import PipelineContext

from agents.agent1_email_reader import Agent1EmailReader
from agents.agent2_metadata_parser import Agent2MetadataParser
from agents.agent3_log_retriever import Agent3LogRetriever
from agents.agent4_error_analyser import Agent4ErrorAnalyser
from agents.agent5_code_investigator import Agent5CodeInvestigator
from agents.agent6_kb_recommender import Agent6KBRecommender

logger = get_logger("PipelineOrchestrator")

PIPELINE_LOG_DIR = "./logs/pipeline_runs"
os.makedirs(PIPELINE_LOG_DIR, exist_ok=True)


class PipelineOrchestrator:
    """
    Runs agents 1-6 in strict sequence, passing a shared PipelineContext.
    On error in any agent, records the error but continues (best-effort).
    """

    AGENTS = [
        (1, Agent1EmailReader),
        (2, Agent2MetadataParser),
        (3, Agent3LogRetriever),
        (4, Agent4ErrorAnalyser),
        (5, Agent5CodeInvestigator),
        (6, Agent6KBRecommender),
    ]

    def run(self, initial_email: Optional[Dict[str, Any]] = None) -> PipelineContext:
        """
        Execute the full 6-agent pipeline.
        If `initial_email` is supplied (for testing), Agent 1 is skipped
        and the dict is placed directly into ctx.raw_email.
        """
        pipeline_id = f"pipe-{uuid.uuid4().hex[:10]}-{datetime.utcnow().strftime('%Y%m%dT%H%M%S')}"
        logger.info("═" * 60)
        logger.info("🚀 Pipeline started | id=%s", pipeline_id)
        logger.info("═" * 60)

        ctx = PipelineContext(pipeline_id=pipeline_id)

        # Inject email for testing scenarios
        if initial_email:
            ctx.raw_email = initial_email
            skip_agent1 = True
        else:
            skip_agent1 = False

        for agent_num, AgentClass in self.AGENTS:
            if agent_num == 1 and skip_agent1:
                logger.info("⤷ Agent 1 skipped (initial_email injected)")
                continue

            agent = AgentClass()
            logger.info("── Running Agent %d (%s) ──", agent_num, AgentClass.NAME)

            try:
                ctx = self._run_with_retry(agent, ctx, agent_num)
            except Exception as exc:
                logger.exception("Agent %d raised unhandled exception: %s", agent_num, exc)
                ctx.add_error(agent_num, f"Unhandled: {exc}")
                # Continue to next agent (best-effort)

        self._save_pipeline_log(ctx)

        if ctx.completed:
            logger.info("✅ Pipeline COMPLETED | id=%s | notifications=%s",
                        pipeline_id, ctx.notification_results)
        else:
            logger.warning("⚠ Pipeline finished with errors | id=%s | errors=%s",
                           pipeline_id, ctx.errors)

        logger.info("═" * 60)
        return ctx

    def _run_with_retry(
        self,
        agent: Any,
        ctx: PipelineContext,
        agent_num: int,
    ) -> PipelineContext:
        max_retries = config.AGENT_MAX_RETRIES
        last_exc = None

        for attempt in range(1, max_retries + 1):
            try:
                return agent.run(ctx)
            except Exception as exc:
                last_exc = exc
                logger.warning(
                    "Agent %d attempt %d/%d failed: %s",
                    agent_num, attempt, max_retries, exc,
                )

        raise last_exc  # type: ignore

    def _save_pipeline_log(self, ctx: PipelineContext) -> None:
        fname = os.path.join(PIPELINE_LOG_DIR, f"{ctx.pipeline_id}.json")
        try:
            with open(fname, "w") as f:
                json.dump(ctx.to_dict(), f, indent=2, default=str)
            logger.debug("Pipeline log saved: %s", fname)
        except OSError as e:
            logger.error("Could not save pipeline log: %s", e)
