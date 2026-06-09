"""
utils/pipeline_context.py
Shared mutable context object that flows through every agent in the pipeline.
Each agent reads from and writes to this object, passing it to the next.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional


@dataclass
class PipelineContext:
    # ── Meta ─────────────────────────────────────────────────────────────
    pipeline_id: str = ""
    started_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    # ── Agent 1 – Raw email ──────────────────────────────────────────────
    raw_email: Dict[str, Any] = field(default_factory=dict)
    # {subject, sender, body, received_at, uid}

    # ── Agent 2 – Parsed metadata ────────────────────────────────────────
    parsed_metadata: Dict[str, Any] = field(default_factory=dict)
    # {service, environment, error_type, error_code, timestamp,
    #  severity, trace_id, host, region, tags[]}

    # ── Agent 3 – Retrieved logs ─────────────────────────────────────────
    retrieved_logs: List[Dict[str, Any]] = field(default_factory=list)
    # [{timestamp, level, message, source_file, line_no, stack_trace}]

    # ── Agent 4 – Error analysis ─────────────────────────────────────────
    error_analysis: Dict[str, Any] = field(default_factory=dict)
    # {root_cause, affected_components[], severity_rating,
    #  error_pattern, confidence_score}

    # ── Agent 5 – Code investigation ─────────────────────────────────────
    code_investigation: Dict[str, Any] = field(default_factory=dict)
    # {files_identified[], code_snippets[], probable_bug_location,
    #  function_name, line_range, suggested_fix_hint}

    # ── Agent 6 – KB lookup + recommendation ─────────────────────────────
    kb_matches: List[Dict[str, Any]] = field(default_factory=list)
    # [{kb_id, title, content, match_score, resolution_steps[]}]

    recommendation: Dict[str, Any] = field(default_factory=dict)
    # {summary, is_new_error, previous_occurrences[], action_items[],
    #  priority, estimated_fix_time, recommended_owner}

    notification_results: Dict[str, Any] = field(default_factory=dict)
    # {email: bool, slack: bool, teams: bool}

    # ── Pipeline status ───────────────────────────────────────────────────
    current_agent: int = 0
    errors: List[str] = field(default_factory=list)
    completed: bool = False

    def to_dict(self) -> Dict[str, Any]:
        import dataclasses
        return dataclasses.asdict(self)

    def add_error(self, agent_num: int, msg: str) -> None:
        self.errors.append(f"[Agent {agent_num}] {msg}")

    def mark_done(self) -> None:
        self.completed = True
