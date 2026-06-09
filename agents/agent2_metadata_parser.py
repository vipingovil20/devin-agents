"""
agents/agent2_metadata_parser.py
════════════════════════════════════════════════════════════════
AGENT 2 — Email Metadata Parser
════════════════════════════════════════════════════════════════
Responsibility:
  • Receive ctx.raw_email from Agent 1.
  • Use LLM + regex heuristics to extract structured metadata:
      service, environment, error_type, error_code, timestamp,
      severity, trace_id, host, region, tags.
  • Persist extracted metadata to the local metadata store
    (JSON file or Redis) for Agent 3 to query.
  • Populate ctx.parsed_metadata.
════════════════════════════════════════════════════════════════
"""

from __future__ import annotations
import json
import os
import re
from datetime import datetime
from typing import Any, Dict

from config.settings import config
from utils.logger import get_logger
from utils.llm_client import ask_llm
from utils.pipeline_context import PipelineContext

logger = get_logger("Agent2.MetadataParser")

METADATA_STORE_PATH = config.METADATA_STORE_PATH
os.makedirs(os.path.dirname(METADATA_STORE_PATH), exist_ok=True)


class Agent2MetadataParser:
    NAME = "Agent2.MetadataParser"

    SYSTEM_PROMPT = """
You are a precise JSON data extractor for DevOps error alert emails.
Given an email subject and body, extract ALL relevant operational metadata.
Respond ONLY with a valid JSON object — no markdown, no preamble.

Required fields:
{
  "service":       string,        // microservice / application name
  "environment":   string,        // production | staging | dev | unknown
  "error_type":    string,        // e.g. NullPointerException, TimeoutError
  "error_code":    string,        // HTTP code or custom error code, or ""
  "error_message": string,        // concise error description
  "timestamp":     string,        // ISO-8601 when the error occurred
  "severity":      string,        // CRITICAL | HIGH | MEDIUM | LOW
  "trace_id":      string,        // distributed trace ID, or ""
  "span_id":       string,        // span ID, or ""
  "host":          string,        // hostname / pod / instance, or ""
  "region":        string,        // cloud region, or ""
  "namespace":     string,        // k8s namespace or module path, or ""
  "tags":          [string],      // additional key:value tags found
  "log_path":      string,        // log file path or log group, or ""
  "repo":          string,        // code repository name, or ""
  "branch":        string         // git branch, or ""
}
""".strip()

    def run(self, ctx: PipelineContext) -> PipelineContext:
        logger.info("▶ Agent 2 started — parsing email metadata")
        ctx.current_agent = 2

        if not ctx.raw_email:
            ctx.add_error(2, "raw_email is empty — Agent 1 may have failed.")
            return ctx

        try:
            metadata = self._extract_metadata(ctx.raw_email)
            ctx.parsed_metadata = metadata

            # Persist to metadata store
            self._persist_metadata(ctx.pipeline_id, metadata)

            logger.info(
                "✔ Agent 2 done | service=%s | env=%s | severity=%s | error_type=%s",
                metadata.get("service"),
                metadata.get("environment"),
                metadata.get("severity"),
                metadata.get("error_type"),
            )

        except Exception as exc:
            ctx.add_error(2, str(exc))
            logger.exception("Agent 2 failed: %s", exc)

        return ctx

    # ------------------------------------------------------------------ #
    #  Core extraction                                                     #
    # ------------------------------------------------------------------ #
    def _extract_metadata(self, raw_email: Dict[str, Any]) -> Dict[str, Any]:
        subject = raw_email.get("subject", "")
        body = raw_email.get("body", "")
        received_at = raw_email.get("received_at", datetime.utcnow().isoformat())

        user_prompt = f"""
EMAIL SUBJECT:
{subject}

EMAIL BODY:
{body[:4000]}

EMAIL RECEIVED AT: {received_at}

Extract all operational metadata and return ONLY the JSON object.
""".strip()

        result = ask_llm(
            system_prompt=self.SYSTEM_PROMPT,
            user_prompt=user_prompt,
            expect_json=True,
        )

        # Augment with email-level fields if LLM left them blank
        if not result.get("timestamp"):
            result["timestamp"] = received_at

        # Run quick regex fallbacks for common patterns
        result = self._regex_fallbacks(result, subject + "\n" + body)

        # Add internal bookkeeping
        result["_source_uid"] = raw_email.get("uid", "")
        result["_parsed_at"] = datetime.utcnow().isoformat()

        return result

    @staticmethod
    def _regex_fallbacks(meta: Dict[str, Any], text: str) -> Dict[str, Any]:
        """Fill critical blanks with regex when LLM missed them."""
        # trace_id
        if not meta.get("trace_id"):
            m = re.search(r"trace[_\-]?id[:\s=]+([a-f0-9\-]{8,})", text, re.IGNORECASE)
            if m:
                meta["trace_id"] = m.group(1)

        # error_code (HTTP)
        if not meta.get("error_code"):
            m = re.search(r"\b(5\d{2}|4\d{2})\b", text)
            if m:
                meta["error_code"] = m.group(1)

        # host
        if not meta.get("host"):
            m = re.search(r"host[:\s=]+(\S+)", text, re.IGNORECASE)
            if m:
                meta["host"] = m.group(1)

        # log_path
        if not meta.get("log_path"):
            m = re.search(r"(/var/log/[^\s]+|/tmp/[^\s]+|logs/[^\s]+)", text)
            if m:
                meta["log_path"] = m.group(1)

        return meta

    # ------------------------------------------------------------------ #
    #  Persistence                                                         #
    # ------------------------------------------------------------------ #
    def _persist_metadata(self, pipeline_id: str, metadata: Dict[str, Any]) -> None:
        store: Dict[str, Any] = {}

        if os.path.exists(METADATA_STORE_PATH):
            try:
                with open(METADATA_STORE_PATH, "r") as f:
                    store = json.load(f)
            except (json.JSONDecodeError, OSError):
                store = {}

        store[pipeline_id] = metadata

        with open(METADATA_STORE_PATH, "w") as f:
            json.dump(store, f, indent=2, default=str)

        logger.debug("Metadata persisted for pipeline_id=%s", pipeline_id)
