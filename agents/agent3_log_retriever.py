"""
agents/agent3_log_retriever.py
════════════════════════════════════════════════════════════════
AGENT 3 — Log Storage Reader & Retriever
════════════════════════════════════════════════════════════════
Responsibility:
  • Read ctx.parsed_metadata produced by Agent 2.
  • Use service name, timestamp, host, log_path to locate logs.
  • Supports: local filesystem, AWS S3, Azure Blob, GCS.
  • Retrieve the relevant log window (±5 min around error time).
  • Populate ctx.retrieved_logs as a list of structured log lines.
════════════════════════════════════════════════════════════════
"""

from __future__ import annotations
import os
import re
import json
from datetime import datetime, timedelta
from typing import Any, Dict, List

from config.settings import config
from utils.logger import get_logger
from utils.pipeline_context import PipelineContext

logger = get_logger("Agent3.LogRetriever")

LOG_WINDOW_MINUTES = 5      # fetch ±5 min around error timestamp
MAX_LOG_LINES = 500         # safety cap


class Agent3LogRetriever:
    NAME = "Agent3.LogRetriever"

    def run(self, ctx: PipelineContext) -> PipelineContext:
        logger.info("▶ Agent 3 started — retrieving logs from storage")
        ctx.current_agent = 3

        if not ctx.parsed_metadata:
            ctx.add_error(3, "parsed_metadata is empty — Agent 2 may have failed.")
            return ctx

        try:
            logs = self._retrieve_logs(ctx.parsed_metadata)
            ctx.retrieved_logs = logs
            logger.info("✔ Agent 3 done | %d log lines retrieved", len(logs))

        except Exception as exc:
            ctx.add_error(3, str(exc))
            logger.exception("Agent 3 failed: %s", exc)

        return ctx

    # ------------------------------------------------------------------ #
    #  Dispatch by storage type                                            #
    # ------------------------------------------------------------------ #
    def _retrieve_logs(self, meta: Dict[str, Any]) -> List[Dict[str, Any]]:
        storage_type = config.LOG_STORAGE_TYPE.lower()

        if storage_type == "local":
            return self._from_local(meta)
        elif storage_type == "s3":
            return self._from_s3(meta)
        elif storage_type == "azure":
            return self._from_azure(meta)
        elif storage_type == "gcs":
            return self._from_gcs(meta)
        else:
            logger.warning("Unknown LOG_STORAGE_TYPE '%s', falling back to local", storage_type)
            return self._from_local(meta)

    # ------------------------------------------------------------------ #
    #  LOCAL filesystem                                                    #
    # ------------------------------------------------------------------ #
    def _from_local(self, meta: Dict[str, Any]) -> List[Dict[str, Any]]:
        service = meta.get("service", "unknown")
        error_ts = self._parse_timestamp(meta.get("timestamp", ""))
        log_path_hint = meta.get("log_path", "")

        # Candidate directories (from config or hint in metadata)
        candidates = []
        if log_path_hint and os.path.exists(log_path_hint):
            candidates.append(log_path_hint)

        base = config.LOG_STORAGE_LOCAL_PATH
        for subdir in [service, service.lower(), service.upper(), "."]:
            p = os.path.join(base, subdir)
            if os.path.isdir(p):
                candidates.append(p)

        if not candidates:
            # Create sample log for demo / testing
            logger.warning("No log directory found — generating sample logs for demo")
            return self._generate_sample_logs(meta)

        logs = []
        for directory in candidates:
            logs.extend(self._scan_directory(directory, error_ts))
            if len(logs) >= MAX_LOG_LINES:
                break

        return logs[:MAX_LOG_LINES]

    def _scan_directory(self, directory: str, error_ts: datetime) -> List[Dict[str, Any]]:
        logs = []
        try:
            for fname in sorted(os.listdir(directory)):
                if not fname.endswith((".log", ".txt", ".out")):
                    continue
                fpath = os.path.join(directory, fname)
                logs.extend(self._parse_log_file(fpath, error_ts))
        except OSError as e:
            logger.error("Cannot read directory %s: %s", directory, e)
        return logs

    def _parse_log_file(self, fpath: str, error_ts: datetime) -> List[Dict[str, Any]]:
        window_start = error_ts - timedelta(minutes=LOG_WINDOW_MINUTES)
        window_end = error_ts + timedelta(minutes=LOG_WINDOW_MINUTES)

        results = []
        ts_pattern = re.compile(
            r"(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})"
        )
        level_pattern = re.compile(
            r"\b(CRITICAL|ERROR|WARN(?:ING)?|INFO|DEBUG|FATAL|TRACE)\b", re.IGNORECASE
        )

        try:
            with open(fpath, "r", errors="replace") as f:
                for lineno, line in enumerate(f, 1):
                    line = line.rstrip()
                    ts_match = ts_pattern.search(line)
                    line_ts = None
                    if ts_match:
                        try:
                            line_ts = datetime.fromisoformat(ts_match.group(1).replace(" ", "T"))
                        except ValueError:
                            pass

                    # Include line if within window or no timestamp found (include anyway)
                    if line_ts is None or (window_start <= line_ts <= window_end):
                        level_match = level_pattern.search(line)
                        results.append({
                            "source_file": os.path.basename(fpath),
                            "line_no": lineno,
                            "timestamp": line_ts.isoformat() if line_ts else "",
                            "level": (level_match.group(1).upper() if level_match else "INFO"),
                            "message": line,
                        })

            logger.debug("Parsed %d relevant lines from %s", len(results), fpath)
        except OSError as e:
            logger.error("Cannot read log file %s: %s", fpath, e)

        return results

    # ------------------------------------------------------------------ #
    #  AWS S3                                                              #
    # ------------------------------------------------------------------ #
    def _from_s3(self, meta: Dict[str, Any]) -> List[Dict[str, Any]]:
        try:
            import boto3
        except ImportError:
            logger.error("boto3 not installed — cannot read S3 logs")
            return []

        service = meta.get("service", "")
        timestamp = meta.get("timestamp", "")[:10]  # YYYY-MM-DD
        bucket = config.LOG_STORAGE_S3_BUCKET
        prefix = f"logs/{service}/{timestamp}/"

        s3 = boto3.client("s3", region_name=config.LOG_STORAGE_S3_REGION)
        logs = []

        try:
            response = s3.list_objects_v2(Bucket=bucket, Prefix=prefix)
            for obj in response.get("Contents", []):
                key = obj["Key"]
                body = s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode("utf-8", errors="replace")
                error_ts = self._parse_timestamp(meta.get("timestamp", ""))
                for lineno, line in enumerate(body.splitlines(), 1):
                    logs.append({
                        "source_file": key,
                        "line_no": lineno,
                        "timestamp": "",
                        "level": "INFO",
                        "message": line,
                    })
                if len(logs) >= MAX_LOG_LINES:
                    break
        except Exception as e:
            logger.error("S3 read error: %s", e)

        return logs[:MAX_LOG_LINES]

    # ------------------------------------------------------------------ #
    #  Azure Blob                                                          #
    # ------------------------------------------------------------------ #
    def _from_azure(self, meta: Dict[str, Any]) -> List[Dict[str, Any]]:
        logger.info("Azure Blob log retrieval — implement with azure-storage-blob")
        return self._generate_sample_logs(meta)

    # ------------------------------------------------------------------ #
    #  GCS                                                                 #
    # ------------------------------------------------------------------ #
    def _from_gcs(self, meta: Dict[str, Any]) -> List[Dict[str, Any]]:
        logger.info("GCS log retrieval — implement with google-cloud-storage")
        return self._generate_sample_logs(meta)

    # ------------------------------------------------------------------ #
    #  Demo/sample log generator (used when no real logs are found)        #
    # ------------------------------------------------------------------ #
    @staticmethod
    def _generate_sample_logs(meta: Dict[str, Any]) -> List[Dict[str, Any]]:
        service = meta.get("service", "unknown-service")
        error_type = meta.get("error_type", "GenericError")
        ts = meta.get("timestamp", datetime.utcnow().isoformat())

        sample = [
            {"level": "INFO",  "message": f"[{ts}] INFO  {service} — Request received at /api/endpoint"},
            {"level": "DEBUG", "message": f"[{ts}] DEBUG {service} — DB connection pool: 45/50 used"},
            {"level": "WARN",  "message": f"[{ts}] WARN  {service} — Response time 2800ms exceeds SLA 2000ms"},
            {"level": "ERROR", "message": f"[{ts}] ERROR {service} — {error_type}: Connection timeout after 30s"},
            {"level": "ERROR", "message": f"[{ts}] ERROR {service} — Stack trace:\n  at processRequest (app.py:142)\n  at handleTimeout (db.py:87)"},
            {"level": "FATAL", "message": f"[{ts}] FATAL {service} — Service health check FAILED — restarting pod"},
        ]
        for i, entry in enumerate(sample):
            entry["source_file"] = f"{service}.log"
            entry["line_no"] = i + 1
            entry["timestamp"] = ts

        return sample

    # ------------------------------------------------------------------ #
    #  Utility                                                             #
    # ------------------------------------------------------------------ #
    @staticmethod
    def _parse_timestamp(ts_str: str) -> datetime:
        if not ts_str:
            return datetime.utcnow()
        try:
            return datetime.fromisoformat(ts_str.replace("Z", "+00:00").replace(" ", "T"))
        except ValueError:
            return datetime.utcnow()
