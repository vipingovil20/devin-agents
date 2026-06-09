"""
agents/agent6_kb_recommender.py
════════════════════════════════════════════════════════════════
AGENT 6 — Knowledge Base Reader + Recommender + Notifier
════════════════════════════════════════════════════════════════
Responsibility:
  Pass A — KB Lookup:
    • Scan the knowledge_base/ folder configured in Devin.
    • Match the error pattern against KB articles.
    • Detect if this is a new or previously-seen error.

  Pass B — Generate Recommendation:
    • Combine error analysis + code investigation + KB matches.
    • Produce a final action plan with priority, owner, ETA.
    • Check occurrence history (metadata store).

  Pass C — Notify:
    • Send formatted recommendation via Email + Slack + Teams.
    • Record notification results in ctx.notification_results.
════════════════════════════════════════════════════════════════
"""

from __future__ import annotations
import json
import os
import re
import smtplib
import glob
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any, Dict, List

from config.settings import config
from utils.logger import get_logger
from utils.llm_client import ask_llm
from utils.pipeline_context import PipelineContext

logger = get_logger("Agent6.KBRecommender")

KB_PATH = config.KNOWLEDGE_BASE_PATH
KB_INDEX = os.path.join(KB_PATH, config.KNOWLEDGE_BASE_INDEX_FILE)
OCCURRENCE_LOG = "./logs/occurrence_history.json"
MAX_KB_CHARS = 6000


class Agent6KBRecommender:
    NAME = "Agent6.KBRecommender"

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ #
    #  Main entry point                                                    #
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ #
    def run(self, ctx: PipelineContext) -> PipelineContext:
        logger.info("▶ Agent 6 started — KB lookup, recommendation & notification")
        ctx.current_agent = 6

        try:
            # ── Pass A: KB Lookup ──────────────────────────────────────────
            logger.info("  Pass A: Reading knowledge base at %s", KB_PATH)
            kb_articles = self._load_kb_articles()
            kb_matches = self._match_kb(ctx, kb_articles)
            ctx.kb_matches = kb_matches
            logger.info("  KB matched %d relevant article(s)", len(kb_matches))

            # ── Pass B: Generate Recommendation ───────────────────────────
            logger.info("  Pass B: Generating recommendation")
            is_new, previous = self._check_occurrence_history(ctx)
            recommendation = self._generate_recommendation(ctx, kb_matches, is_new, previous)
            ctx.recommendation = recommendation
            logger.info(
                "  Recommendation: priority=%s | is_new=%s | action_items=%d",
                recommendation.get("priority"),
                is_new,
                len(recommendation.get("action_items", [])),
            )

            # ── Record occurrence ──────────────────────────────────────────
            self._record_occurrence(ctx, recommendation)

            # ── Pass C: Notify ─────────────────────────────────────────────
            logger.info("  Pass C: Sending notifications")
            results = self._notify_all(ctx, recommendation)
            ctx.notification_results = results

            ctx.mark_done()
            logger.info("✔ Agent 6 done | notifications=%s", results)

        except Exception as exc:
            ctx.add_error(6, str(exc))
            logger.exception("Agent 6 failed: %s", exc)

        return ctx

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ #
    #  PASS A — Knowledge Base                                             #
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ #
    def _load_kb_articles(self) -> List[Dict[str, Any]]:
        articles = []
        os.makedirs(KB_PATH, exist_ok=True)

        # Load index if present
        if os.path.exists(KB_INDEX):
            try:
                with open(KB_INDEX) as f:
                    return json.load(f)
            except Exception as e:
                logger.warning("KB index parse error: %s — scanning folder", e)

        # Scan markdown / text files
        patterns = [
            os.path.join(KB_PATH, "**", "*.md"),
            os.path.join(KB_PATH, "**", "*.txt"),
            os.path.join(KB_PATH, "**", "*.json"),
        ]
        for pattern in patterns:
            for fpath in glob.glob(pattern, recursive=True):
                try:
                    with open(fpath, errors="replace") as f:
                        content = f.read()
                    articles.append({
                        "kb_id": os.path.relpath(fpath, KB_PATH),
                        "title": os.path.splitext(os.path.basename(fpath))[0].replace("-", " ").replace("_", " ").title(),
                        "content": content,
                        "path": fpath,
                    })
                except OSError:
                    pass

        if not articles:
            # Demo KB article
            articles = self._demo_kb_articles()
            logger.info("No KB articles found — using built-in demo articles")

        logger.debug("Loaded %d KB articles", len(articles))
        return articles

    @staticmethod
    def _demo_kb_articles() -> List[Dict[str, Any]]:
        return [
            {
                "kb_id": "db-timeout-001",
                "title": "Database Connection Timeout",
                "content": (
                    "## Database Connection Timeout\n"
                    "**Symptoms**: Service returns 503; logs show 'Connection timeout after Xs'.\n"
                    "**Root Cause**: Connection pool exhaustion or DB overload.\n"
                    "**Resolution Steps**:\n"
                    "1. Check DB CPU/connections: `SHOW PROCESSLIST;`\n"
                    "2. Kill long-running queries.\n"
                    "3. Scale connection pool: increase `DB_MAX_CONNECTIONS`.\n"
                    "4. Enable read replicas for read-heavy workloads.\n"
                    "**Previously Resolved**: 2024-08-10 by ops-team."
                ),
            },
            {
                "kb_id": "oom-002",
                "title": "Out of Memory / Memory Leak",
                "content": (
                    "## OOM / Memory Leak\n"
                    "**Symptoms**: Pod restarted with OOMKilled; heap growing unbounded.\n"
                    "**Root Cause**: Unclosed resources, large in-memory caches, unbounded queues.\n"
                    "**Resolution Steps**:\n"
                    "1. Increase pod memory limit temporarily.\n"
                    "2. Profile heap: attach pprof or py-spy.\n"
                    "3. Identify largest allocations and add eviction/TTL.\n"
                    "4. Review recent PRs for cache or list growth.\n"
                ),
            },
            {
                "kb_id": "network-partition-003",
                "title": "Network Partition / Service Unreachable",
                "content": (
                    "## Network Partition\n"
                    "**Symptoms**: ECONNREFUSED, 502/504 errors, health checks failing.\n"
                    "**Root Cause**: DNS misconfiguration, firewall rule, or pod restart.\n"
                    "**Resolution Steps**:\n"
                    "1. Run `curl -v <service-url>` from within the cluster.\n"
                    "2. Check DNS: `nslookup <service>.<namespace>.svc.cluster.local`.\n"
                    "3. Verify NetworkPolicy / security group allows egress.\n"
                    "4. Restart the downstream service if pod is in CrashLoopBackOff.\n"
                ),
            },
        ]

    def _match_kb(self, ctx: PipelineContext, articles: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        analysis = ctx.error_analysis
        meta = ctx.parsed_metadata

        # Build a compact KB text
        kb_text = ""
        for a in articles:
            entry = f"\n---\nKB_ID: {a['kb_id']}\nTITLE: {a['title']}\n{a['content'][:800]}\n"
            if len(kb_text) + len(entry) > MAX_KB_CHARS:
                break
            kb_text += entry

        system = """
You are a knowledge-base matching expert.
Given error metadata and a list of KB articles, find the most relevant ones.
Return ONLY a JSON array:
[
  {
    "kb_id": string,
    "title": string,
    "match_score": number,       // 0.0–1.0
    "match_reason": string,
    "resolution_steps": [string]
  }
]
Only include articles with match_score >= 0.4. Max 3 results.
""".strip()

        user = f"""
ERROR PATTERN: {analysis.get('error_pattern', '')}
ERROR CATEGORY: {analysis.get('error_category', '')}
ROOT CAUSE: {analysis.get('root_cause', '')}
SERVICE: {meta.get('service', '')}

KNOWLEDGE BASE ARTICLES:
{kb_text}

Return the matched articles JSON array.
""".strip()

        matches = ask_llm(system_prompt=system, user_prompt=user, expect_json=True)
        if not isinstance(matches, list):
            return []
        return matches

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ #
    #  PASS B — Recommendation                                             #
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ #
    def _check_occurrence_history(self, ctx: PipelineContext):
        os.makedirs(os.path.dirname(OCCURRENCE_LOG) or ".", exist_ok=True)
        history: Dict[str, Any] = {}
        if os.path.exists(OCCURRENCE_LOG):
            try:
                with open(OCCURRENCE_LOG) as f:
                    history = json.load(f)
            except Exception:
                history = {}

        key = f"{ctx.parsed_metadata.get('service','?')}::{ctx.error_analysis.get('error_pattern','?')}"
        previous = history.get(key, [])
        is_new = len(previous) == 0

        return is_new, previous

    def _record_occurrence(self, ctx: PipelineContext, recommendation: Dict[str, Any]) -> None:
        history: Dict[str, Any] = {}
        if os.path.exists(OCCURRENCE_LOG):
            try:
                with open(OCCURRENCE_LOG) as f:
                    history = json.load(f)
            except Exception:
                history = {}

        key = f"{ctx.parsed_metadata.get('service','?')}::{ctx.error_analysis.get('error_pattern','?')}"
        record = {
            "pipeline_id": ctx.pipeline_id,
            "timestamp": datetime.utcnow().isoformat(),
            "severity": ctx.error_analysis.get("severity_rating"),
            "recommendation_summary": recommendation.get("summary", "")[:200],
        }
        history.setdefault(key, []).append(record)

        with open(OCCURRENCE_LOG, "w") as f:
            json.dump(history, f, indent=2, default=str)

    def _generate_recommendation(
        self,
        ctx: PipelineContext,
        kb_matches: List[Dict[str, Any]],
        is_new: bool,
        previous: List[Dict[str, Any]],
    ) -> Dict[str, Any]:

        system = """
You are a senior SRE generating an actionable incident recommendation report.
Combine all inputs and return ONLY this JSON object (no markdown):

{
  "summary":              string,   // 2-3 sentence executive summary
  "is_new_error":         boolean,
  "previous_occurrences": number,
  "priority":             string,   // P1 | P2 | P3 | P4
  "action_items":         [string], // ordered list of concrete steps
  "immediate_actions":    [string], // steps to take in next 15 minutes
  "long_term_fixes":      [string], // permanent remediation steps
  "recommended_owner":    string,   // team or role responsible
  "estimated_fix_time":   string,   // e.g. "2-4 hours"
  "escalation_needed":    boolean,
  "escalate_to":          string,
  "monitoring_checks":    [string], // alerts/dashboards to watch
  "communication_notes":  string    // what to tell stakeholders
}
""".strip()

        user = f"""
METADATA: {json.dumps(ctx.parsed_metadata, default=str)}
ERROR ANALYSIS: {json.dumps(ctx.error_analysis, default=str)}
CODE INVESTIGATION: {json.dumps(ctx.code_investigation, default=str)}
KB MATCHES: {json.dumps(kb_matches, default=str)}
IS NEW ERROR: {is_new}
PREVIOUS OCCURRENCES: {len(previous)}
OCCURRENCE HISTORY: {json.dumps(previous[-3:], default=str)}

Generate the incident recommendation JSON.
""".strip()

        return ask_llm(system_prompt=system, user_prompt=user, expect_json=True)

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ #
    #  PASS C — Notifications                                              #
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ #
    def _notify_all(self, ctx: PipelineContext, rec: Dict[str, Any]) -> Dict[str, bool]:
        results = {"email": False, "slack": False, "teams": False}

        report = self._build_report_text(ctx, rec)
        html_report = self._build_html_report(ctx, rec)

        # Email
        try:
            self._send_email(ctx, rec, html_report)
            results["email"] = True
            logger.info("  ✔ Email sent to %s", config.EMAIL_RECIPIENTS)
        except Exception as e:
            logger.error("  ✗ Email failed: %s", e)

        # Slack
        try:
            self._send_slack(ctx, rec, report)
            results["slack"] = True
            logger.info("  ✔ Slack message sent to %s", config.SLACK_CHANNEL)
        except Exception as e:
            logger.error("  ✗ Slack failed: %s", e)

        # Teams
        try:
            self._send_teams(ctx, rec, report)
            results["teams"] = True
            logger.info("  ✔ Teams message sent")
        except Exception as e:
            logger.error("  ✗ Teams failed: %s", e)

        return results

    # ------------------------------------------------------------------ #
    #  Email                                                               #
    # ------------------------------------------------------------------ #
    def _send_email(self, ctx: PipelineContext, rec: Dict[str, Any], html: str) -> None:
        if not config.EMAIL_SMTP_USER or not config.EMAIL_RECIPIENTS:
            logger.warning("Email SMTP not configured — skipping")
            return

        msg = MIMEMultipart("alternative")
        msg["Subject"] = (
            f"[{rec.get('priority','?')}] Incident Recommendation — "
            f"{ctx.parsed_metadata.get('service','?')} | "
            f"{'🆕 NEW' if rec.get('is_new_error') else '🔁 RECURRING'} Error"
        )
        msg["From"] = config.EMAIL_SMTP_USER
        msg["To"] = ", ".join(config.EMAIL_RECIPIENTS)

        msg.attach(MIMEText(self._build_report_text(ctx, rec), "plain"))
        msg.attach(MIMEText(html, "html"))

        with smtplib.SMTP(config.EMAIL_SMTP_HOST, config.EMAIL_SMTP_PORT) as smtp:
            smtp.starttls()
            smtp.login(config.EMAIL_SMTP_USER, config.EMAIL_SMTP_PASSWORD)
            smtp.sendmail(config.EMAIL_SMTP_USER, config.EMAIL_RECIPIENTS, msg.as_string())

    # ------------------------------------------------------------------ #
    #  Slack                                                               #
    # ------------------------------------------------------------------ #
    def _send_slack(self, ctx: PipelineContext, rec: Dict[str, Any], report: str) -> None:
        if not config.SLACK_BOT_TOKEN:
            logger.warning("Slack token not configured — skipping")
            return

        from slack_sdk import WebClient
        client = WebClient(token=config.SLACK_BOT_TOKEN)

        priority = rec.get("priority", "?")
        service = ctx.parsed_metadata.get("service", "?")
        is_new = rec.get("is_new_error", True)
        severity = ctx.error_analysis.get("severity_rating", "?")

        blocks = [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": f"🚨 [{priority}] Incident Recommendation — {service}",
                },
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*Status:* {'🆕 NEW Error' if is_new else '🔁 RECURRING Error'}"},
                    {"type": "mrkdwn", "text": f"*Severity:* {severity}/10"},
                    {"type": "mrkdwn", "text": f"*Owner:* {rec.get('recommended_owner','?')}"},
                    {"type": "mrkdwn", "text": f"*ETA:* {rec.get('estimated_fix_time','?')}"},
                ],
            },
            {"type": "divider"},
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": f"*Summary:*\n{rec.get('summary','')}"},
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": "*Immediate Actions:*\n" + "\n".join(
                        f"• {a}" for a in rec.get("immediate_actions", [])
                    ),
                },
            },
            {
                "type": "context",
                "elements": [
                    {"type": "mrkdwn", "text": f"Pipeline ID: `{ctx.pipeline_id}`"}
                ],
            },
        ]

        client.chat_postMessage(channel=config.SLACK_CHANNEL, blocks=blocks)

    # ------------------------------------------------------------------ #
    #  Microsoft Teams                                                     #
    # ------------------------------------------------------------------ #
    def _send_teams(self, ctx: PipelineContext, rec: Dict[str, Any], report: str) -> None:
        if not config.TEAMS_WEBHOOK_URL:
            logger.warning("Teams webhook not configured — skipping")
            return

        import requests

        service = ctx.parsed_metadata.get("service", "?")
        priority = rec.get("priority", "?")
        is_new = rec.get("is_new_error", True)

        payload = {
            "@type": "MessageCard",
            "@context": "http://schema.org/extensions",
            "themeColor": "FF0000" if priority in ("P1", "P2") else "FFA500",
            "summary": f"[{priority}] Incident — {service}",
            "sections": [
                {
                    "activityTitle": f"🚨 [{priority}] Incident Recommendation — {service}",
                    "activitySubtitle": f"{'🆕 NEW' if is_new else '🔁 RECURRING'} | Severity: {ctx.error_analysis.get('severity_rating',0)}/10",
                    "facts": [
                        {"name": "Root Cause", "value": ctx.error_analysis.get("root_cause", "")[:200]},
                        {"name": "Owner", "value": rec.get("recommended_owner", "?")},
                        {"name": "ETA", "value": rec.get("estimated_fix_time", "?")},
                        {"name": "Pipeline ID", "value": ctx.pipeline_id},
                    ],
                    "text": rec.get("summary", ""),
                },
                {
                    "title": "Immediate Actions",
                    "text": "\n".join(f"• {a}" for a in rec.get("immediate_actions", [])),
                },
            ],
        }

        resp = requests.post(config.TEAMS_WEBHOOK_URL, json=payload, timeout=15)
        resp.raise_for_status()

    # ------------------------------------------------------------------ #
    #  Report builders                                                     #
    # ------------------------------------------------------------------ #
    @staticmethod
    def _build_report_text(ctx: PipelineContext, rec: Dict[str, Any]) -> str:
        meta = ctx.parsed_metadata
        analysis = ctx.error_analysis
        code = ctx.code_investigation
        lines = [
            "=" * 70,
            f"INCIDENT RECOMMENDATION REPORT",
            f"Pipeline ID : {ctx.pipeline_id}",
            f"Generated   : {datetime.utcnow().isoformat()}Z",
            "=" * 70,
            "",
            f"SERVICE     : {meta.get('service','?')}",
            f"ENVIRONMENT : {meta.get('environment','?')}",
            f"SEVERITY    : {analysis.get('severity_rating','?')}/10",
            f"PRIORITY    : {rec.get('priority','?')}",
            f"ERROR TYPE  : {'NEW 🆕' if rec.get('is_new_error') else 'RECURRING 🔁'} — {meta.get('error_type','')}",
            f"OCCURRENCES : {rec.get('previous_occurrences',0)}",
            "",
            "─" * 70,
            "EXECUTIVE SUMMARY",
            "─" * 70,
            rec.get("summary", ""),
            "",
            "─" * 70,
            "ROOT CAUSE",
            "─" * 70,
            analysis.get("root_cause", ""),
            "",
            "─" * 70,
            "IMMEDIATE ACTIONS (next 15 min)",
            "─" * 70,
        ]
        for i, action in enumerate(rec.get("immediate_actions", []), 1):
            lines.append(f"  {i}. {action}")

        lines += [
            "",
            "─" * 70,
            "FULL ACTION PLAN",
            "─" * 70,
        ]
        for i, action in enumerate(rec.get("action_items", []), 1):
            lines.append(f"  {i}. {action}")

        lines += [
            "",
            "─" * 70,
            "CODE INVESTIGATION",
            "─" * 70,
            f"  Bug Location : {code.get('probable_bug_location','')}",
            f"  Function     : {code.get('function_name','')}",
            f"  Suggested Fix: {code.get('suggested_fix','')}",
            f"  Fix Complexity: {code.get('fix_complexity','')}",
            "",
            "─" * 70,
            "MONITORING CHECKS",
            "─" * 70,
        ]
        for check in rec.get("monitoring_checks", []):
            lines.append(f"  • {check}")

        lines += [
            "",
            "─" * 70,
            "COMMUNICATION",
            "─" * 70,
            rec.get("communication_notes", ""),
            "",
            "─" * 70,
            f"OWNER : {rec.get('recommended_owner','?')}  |  ETA: {rec.get('estimated_fix_time','?')}",
            "=" * 70,
        ]
        return "\n".join(lines)

    @staticmethod
    def _build_html_report(ctx: PipelineContext, rec: Dict[str, Any]) -> str:
        meta = ctx.parsed_metadata
        analysis = ctx.error_analysis
        code = ctx.code_investigation
        priority = rec.get("priority", "?")
        is_new = rec.get("is_new_error", True)

        color = {"P1": "#d32f2f", "P2": "#f57c00", "P3": "#388e3c", "P4": "#1976d2"}.get(priority, "#555")

        def li_items(items):
            return "".join(f"<li>{i}</li>" for i in items)

        return f"""
<html><body style="font-family:Arial,sans-serif;max-width:800px;margin:auto;padding:20px;">
  <div style="background:{color};color:white;padding:16px;border-radius:8px 8px 0 0;">
    <h2 style="margin:0">[{priority}] Incident Recommendation — {meta.get('service','?')}</h2>
    <p style="margin:4px 0 0">{'🆕 NEW Error' if is_new else '🔁 RECURRING Error'} &nbsp;|&nbsp;
       Severity: {analysis.get('severity_rating','?')}/10 &nbsp;|&nbsp;
       Pipeline: {ctx.pipeline_id}</p>
  </div>
  <div style="border:1px solid #ddd;padding:16px;border-radius:0 0 8px 8px;">
    <h3>Executive Summary</h3>
    <p>{rec.get('summary','')}</p>

    <h3>Root Cause</h3>
    <p>{analysis.get('root_cause','')}</p>
    <p><em>{analysis.get('root_cause_detail','')}</em></p>

    <h3>⚡ Immediate Actions (next 15 min)</h3>
    <ol>{li_items(rec.get('immediate_actions',[]))}</ol>

    <h3>Full Action Plan</h3>
    <ol>{li_items(rec.get('action_items',[]))}</ol>

    <h3>Code Investigation</h3>
    <table style="width:100%;border-collapse:collapse;">
      <tr><td style="padding:4px;font-weight:bold">Bug Location</td>
          <td><code>{code.get('probable_bug_location','')}</code></td></tr>
      <tr><td style="padding:4px;font-weight:bold">Function</td>
          <td><code>{code.get('function_name','')}</code></td></tr>
      <tr><td style="padding:4px;font-weight:bold">Suggested Fix</td>
          <td>{code.get('suggested_fix','')}</td></tr>
      <tr><td style="padding:4px;font-weight:bold">Complexity</td>
          <td>{code.get('fix_complexity','')} / Risk: {code.get('risk_of_fix','')}</td></tr>
    </table>

    <h3>Monitoring Checks</h3>
    <ul>{li_items(rec.get('monitoring_checks',[]))}</ul>

    <h3>Long-term Fixes</h3>
    <ul>{li_items(rec.get('long_term_fixes',[]))}</ul>

    <hr>
    <p><strong>Owner:</strong> {rec.get('recommended_owner','?')} &nbsp;|&nbsp;
       <strong>ETA:</strong> {rec.get('estimated_fix_time','?')} &nbsp;|&nbsp;
       <strong>Escalation Needed:</strong> {'Yes → ' + rec.get('escalate_to','') if rec.get('escalation_needed') else 'No'}</p>
    <p style="color:#888;font-size:12px">Generated at {datetime.utcnow().isoformat()}Z by Devin AI Multi-Agent System</p>
  </div>
</body></html>
""".strip()
