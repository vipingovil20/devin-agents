"""
agents/agent5_code_investigator.py
════════════════════════════════════════════════════════════════
AGENT 5 — Code Investigator
════════════════════════════════════════════════════════════════
Responsibility:
  • Receive ctx.error_analysis from Agent 4.
  • If needs_code_investigation is True, identify the relevant
    source files from the repo (or workspace path).
  • Read those files and use LLM to pinpoint the exact bug
    location, function, and suggest a fix hint.
  • Populate ctx.code_investigation.
════════════════════════════════════════════════════════════════
"""

from __future__ import annotations
import os
import glob
import json
from typing import Any, Dict, List

from config.settings import config
from utils.logger import get_logger
from utils.llm_client import ask_llm
from utils.pipeline_context import PipelineContext

logger = get_logger("Agent5.CodeInvestigator")

REPO_ROOT = os.getenv("REPO_ROOT", "./")   # configure where your code lives
MAX_FILE_CHARS = 4000
MAX_FILES = 5


class Agent5CodeInvestigator:
    NAME = "Agent5.CodeInvestigator"

    SYSTEM_PROMPT = """
You are a principal software engineer performing code-level root-cause analysis.
You will receive:
  1. Error analysis output from an SRE agent.
  2. Relevant source code snippets.

Return ONLY a JSON object — no preamble, no markdown:

{
  "files_identified":      [string],      // list of relevant file paths
  "probable_bug_location": string,        // "file.py:function_name:line_range"
  "function_name":         string,        // name of the offending function
  "line_range":            string,        // "120-135"
  "code_snippet":          string,        // the buggy code block (verbatim)
  "bug_description":       string,        // what exactly is wrong
  "suggested_fix":         string,        // concrete fix recommendation
  "fix_complexity":        string,        // trivial | simple | moderate | complex
  "risk_of_fix":           string,        // low | medium | high
  "unit_test_suggestion":  string,        // suggested test to prevent regression
  "related_pr_or_commit":  string         // if identifiable, "" otherwise
}
""".strip()

    IDENTIFY_FILES_PROMPT = """
You are a DevOps/SRE expert. Given an error analysis, identify the most likely
source code files involved. Return ONLY a JSON array of file glob patterns
(relative to the repo root). For example:
["src/db/*.py", "services/payment/*.py", "utils/retry.py"]
No preamble, no markdown — only the JSON array.
""".strip()

    def run(self, ctx: PipelineContext) -> PipelineContext:
        logger.info("▶ Agent 5 started — investigating code")
        ctx.current_agent = 5

        analysis = ctx.error_analysis
        if not analysis:
            ctx.add_error(5, "error_analysis is empty — Agent 4 may have failed.")
            return ctx

        if not analysis.get("needs_code_investigation", True):
            logger.info("Agent 4 indicated no code investigation needed — skipping.")
            ctx.code_investigation = {
                "files_identified": [],
                "probable_bug_location": "",
                "function_name": "",
                "line_range": "",
                "code_snippet": "",
                "bug_description": "Code investigation skipped — error is infrastructure-level.",
                "suggested_fix": analysis.get("root_cause", ""),
                "fix_complexity": "N/A",
                "risk_of_fix": "N/A",
                "unit_test_suggestion": "",
                "related_pr_or_commit": "",
            }
            return ctx

        try:
            # Step 1: Ask LLM which files to look at
            file_globs = self._identify_relevant_files(analysis, ctx.parsed_metadata)

            # Step 2: Read those files from repo
            code_snippets = self._load_code_snippets(file_globs)

            # Step 3: Deep-dive analysis
            investigation = self._investigate(analysis, code_snippets)
            ctx.code_investigation = investigation

            logger.info(
                "✔ Agent 5 done | bug_location=%s | complexity=%s | fix_risk=%s",
                investigation.get("probable_bug_location", "unknown"),
                investigation.get("fix_complexity"),
                investigation.get("risk_of_fix"),
            )

        except Exception as exc:
            ctx.add_error(5, str(exc))
            logger.exception("Agent 5 failed: %s", exc)

        return ctx

    # ------------------------------------------------------------------ #
    #  Step 1: Identify relevant source files                              #
    # ------------------------------------------------------------------ #
    def _identify_relevant_files(
        self, analysis: Dict[str, Any], meta: Dict[str, Any]
    ) -> List[str]:

        user_prompt = f"""
ERROR ANALYSIS:
{json.dumps(analysis, indent=2, default=str)}

SERVICE: {meta.get('service', '')}
REPO: {meta.get('repo', '')}
NAMESPACE: {meta.get('namespace', '')}

Return a JSON array of file glob patterns relative to repo root.
""".strip()

        globs = ask_llm(
            system_prompt=self.IDENTIFY_FILES_PROMPT,
            user_prompt=user_prompt,
            expect_json=True,
        )

        if not isinstance(globs, list):
            globs = ["**/*.py"]   # fallback

        logger.debug("File globs from LLM: %s", globs)
        return globs

    # ------------------------------------------------------------------ #
    #  Step 2: Load source files                                           #
    # ------------------------------------------------------------------ #
    def _load_code_snippets(self, file_globs: List[str]) -> Dict[str, str]:
        snippets: Dict[str, str] = {}
        files_found = 0

        for pattern in file_globs:
            full_pattern = os.path.join(REPO_ROOT, pattern)
            matches = glob.glob(full_pattern, recursive=True)
            for fpath in matches:
                if files_found >= MAX_FILES:
                    break
                if not os.path.isfile(fpath):
                    continue
                try:
                    with open(fpath, "r", errors="replace") as f:
                        content = f.read(MAX_FILE_CHARS)
                    snippets[fpath] = content
                    files_found += 1
                    logger.debug("Loaded source file: %s (%d chars)", fpath, len(content))
                except OSError as e:
                    logger.warning("Cannot read %s: %s", fpath, e)

        if not snippets:
            logger.warning("No source files found — using placeholder for demo")
            snippets["<no-files-found>"] = (
                "# No source files found in REPO_ROOT.\n"
                "# Configure REPO_ROOT env variable to point to your codebase.\n"
            )

        return snippets

    # ------------------------------------------------------------------ #
    #  Step 3: LLM code investigation                                     #
    # ------------------------------------------------------------------ #
    def _investigate(
        self, analysis: Dict[str, Any], snippets: Dict[str, str]
    ) -> Dict[str, Any]:

        code_block = ""
        for fpath, content in snippets.items():
            code_block += f"\n### FILE: {fpath}\n```\n{content}\n```\n"

        user_prompt = f"""
ERROR ANALYSIS:
{json.dumps(analysis, indent=2, default=str)}

SOURCE CODE:
{code_block[:10000]}

Identify the exact bug location and provide fix recommendations. Return ONLY the JSON object.
""".strip()

        return ask_llm(
            system_prompt=self.SYSTEM_PROMPT,
            user_prompt=user_prompt,
            expect_json=True,
        )
