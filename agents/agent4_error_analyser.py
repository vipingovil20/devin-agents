"""
agents/agent4_error_analyser.py
════════════════════════════════════════════════════════════════
AGENT 4 — Error Analyser
════════════════════════════════════════════════════════════════
Responsibility:
  • Consume ctx.retrieved_logs + ctx.parsed_metadata.
  • Use LLM to deeply analyse the error:
      – Root cause identification
      – Affected components
      – Error pattern classification
      – Severity rating (1–10)
      – Confidence score
  • Populate ctx.error_analysis.
════════════════════════════════════════════════════════════════
"""

from __future__ import annotations
import json
from typing import Any, Dict, List

from config.settings import config
from utils.logger import get_logger
from utils.llm_client import ask_llm
from utils.pipeline_context import PipelineContext

logger = get_logger("Agent4.ErrorAnalyser")

MAX_LOG_CHARS = 8000   # Trim logs sent to LLM to stay within context


class Agent4ErrorAnalyser:
    NAME = "Agent4.ErrorAnalyser"

    SYSTEM_PROMPT = """
You are a senior Site Reliability Engineer and debugging expert.
You will be given:
  1. Structured metadata extracted from an error alert email.
  2. Relevant log lines retrieved from log storage.

Your job is to perform a thorough root-cause analysis and return ONLY a JSON object.
No preamble, no markdown. Return ONLY this JSON structure:

{
  "root_cause":            string,        // concise 1-2 sentence root cause
  "root_cause_detail":     string,        // detailed explanation
  "affected_components":   [string],      // list of services/modules impacted
  "error_pattern":         string,        // e.g. "database_timeout" | "memory_leak" | "network_partition" | "misconfiguration" | "code_bug"
  "error_category":        string,        // Infrastructure | Application | Network | Security | Data | Unknown
  "severity_rating":       number,        // 1 (low) to 10 (critical)
  "confidence_score":      number,        // 0.0 to 1.0 — how confident is the analysis
  "contributing_factors":  [string],      // other factors that made it worse
  "timeline_summary":      string,        // what happened in chronological order
  "first_error_timestamp": string,        // ISO-8601 of earliest error signal
  "blast_radius":          string,        // estimated user/system impact
  "reproduction_steps":    [string],      // how to reproduce (if determinable)
  "needs_code_investigation": boolean     // true if code review is required
}
""".strip()

    def run(self, ctx: PipelineContext) -> PipelineContext:
        logger.info("▶ Agent 4 started — analysing error")
        ctx.current_agent = 4

        if not ctx.retrieved_logs and not ctx.parsed_metadata:
            ctx.add_error(4, "No logs or metadata available for analysis.")
            return ctx

        try:
            analysis = self._analyse(ctx.parsed_metadata, ctx.retrieved_logs)
            ctx.error_analysis = analysis

            logger.info(
                "✔ Agent 4 done | root_cause=%s | severity=%s/10 | pattern=%s | confidence=%.2f",
                analysis.get("root_cause", "")[:80],
                analysis.get("severity_rating"),
                analysis.get("error_pattern"),
                analysis.get("confidence_score", 0),
            )

        except Exception as exc:
            ctx.add_error(4, str(exc))
            logger.exception("Agent 4 failed: %s", exc)

        return ctx

    # ------------------------------------------------------------------ #
    #  LLM analysis                                                        #
    # ------------------------------------------------------------------ #
    def _analyse(
        self,
        meta: Dict[str, Any],
        logs: List[Dict[str, Any]],
    ) -> Dict[str, Any]:

        # Build a compact log dump (ERROR/FATAL lines first, then others)
        error_lines = [l for l in logs if l.get("level") in ("ERROR", "FATAL", "CRITICAL")]
        other_lines = [l for l in logs if l.get("level") not in ("ERROR", "FATAL", "CRITICAL")]
        ordered = error_lines + other_lines

        log_text = "\n".join(
            f"[{l.get('timestamp','')}] {l.get('level','?'):8s} {l.get('message','')}"
            for l in ordered
        )
        if len(log_text) > MAX_LOG_CHARS:
            log_text = log_text[:MAX_LOG_CHARS] + "\n... [truncated]"

        user_prompt = f"""
=== METADATA ===
{json.dumps(meta, indent=2, default=str)}

=== LOG LINES ({len(logs)} total, showing up to {MAX_LOG_CHARS} chars) ===
{log_text}

Perform root-cause analysis and return the JSON object described in your instructions.
""".strip()

        return ask_llm(
            system_prompt=self.SYSTEM_PROMPT,
            user_prompt=user_prompt,
            expect_json=True,
        )
