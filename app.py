"""
app.py — Devin AI Multi-Agent System — Flask Application
════════════════════════════════════════════════════════════════
REST API Endpoints:
  POST /api/pipeline/run            — trigger full pipeline
  POST /api/pipeline/run-test       — trigger with mock email (no IMAP)
  GET  /api/pipeline/<id>/status    — fetch pipeline result by ID
  GET  /api/pipeline/list           — list recent pipeline runs
  POST /api/agents/<n>/run          — run a single agent (debug)
  GET  /api/health                  — health check
  GET  /api/kb/list                 — list KB articles
  POST /api/kb/add                  — add a KB article
════════════════════════════════════════════════════════════════
"""

from __future__ import annotations
import json
import os
import threading
from datetime import datetime
from flask import Flask, request, jsonify
from flask_cors import CORS

from config.settings import config
from utils.logger import get_logger
from utils.pipeline_context import PipelineContext
from agents.pipeline_orchestrator import PipelineOrchestrator

logger = get_logger("FlaskApp")

app = Flask(__name__)
CORS(app)
app.config["SECRET_KEY"] = config.SECRET_KEY

PIPELINE_LOG_DIR = "./logs/pipeline_runs"
KB_PATH = config.KNOWLEDGE_BASE_PATH
os.makedirs(PIPELINE_LOG_DIR, exist_ok=True)
os.makedirs(KB_PATH, exist_ok=True)


# ══════════════════════════════════════════════════════════════════════════ #
#  Health                                                                    #
# ══════════════════════════════════════════════════════════════════════════ #

@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({
        "status": "ok",
        "timestamp": datetime.utcnow().isoformat(),
        "version": "1.0.0",
        "agents": 6,
        "pipeline_mode": config.PIPELINE_MODE,
    })


# ══════════════════════════════════════════════════════════════════════════ #
#  Pipeline — full run (reads IMAP)                                          #
# ══════════════════════════════════════════════════════════════════════════ #

@app.route("/api/pipeline/run", methods=["POST"])
def run_pipeline():
    """Trigger the complete 6-agent pipeline (reads real email from IMAP)."""
    async_run = request.json.get("async", False) if request.is_json else False

    if async_run:
        # Fire and forget in a background thread
        thread = threading.Thread(target=_run_pipeline_bg, args=(None,), daemon=True)
        thread.start()
        return jsonify({"status": "started", "message": "Pipeline running in background."}), 202

    orchestrator = PipelineOrchestrator()
    ctx = orchestrator.run()
    return jsonify(_ctx_summary(ctx)), 200 if ctx.completed else 207


# ══════════════════════════════════════════════════════════════════════════ #
#  Pipeline — test run (inject mock email, skips IMAP)                       #
# ══════════════════════════════════════════════════════════════════════════ #

@app.route("/api/pipeline/run-test", methods=["POST"])
def run_pipeline_test():
    """
    Inject a mock error email for end-to-end testing without a real mailbox.
    Body (JSON):
      {
        "email": {
          "subject": "ERROR ALERT: PaymentService - Database timeout",
          "sender": "monitoring@company.com",
          "body": "...",
          "received_at": "2025-01-15T14:30:00Z"
        },
        "async": false
      }
    """
    payload = request.get_json(force=True)
    mock_email = payload.get("email") or _default_mock_email()
    async_run = payload.get("async", False)

    # Ensure required keys
    mock_email.setdefault("uid", "mock-001")
    mock_email.setdefault("message_id", "<mock@test>")
    mock_email.setdefault("received_at", datetime.utcnow().isoformat())
    mock_email.setdefault("raw_headers", {})

    if async_run:
        thread = threading.Thread(target=_run_pipeline_bg, args=(mock_email,), daemon=True)
        thread.start()
        return jsonify({"status": "started", "message": "Test pipeline running in background."}), 202

    orchestrator = PipelineOrchestrator()
    ctx = orchestrator.run(initial_email=mock_email)
    return jsonify(_ctx_summary(ctx)), 200 if ctx.completed else 207


# ══════════════════════════════════════════════════════════════════════════ #
#  Pipeline — status                                                         #
# ══════════════════════════════════════════════════════════════════════════ #

@app.route("/api/pipeline/<pipeline_id>/status", methods=["GET"])
def pipeline_status(pipeline_id: str):
    fpath = os.path.join(PIPELINE_LOG_DIR, f"{pipeline_id}.json")
    if not os.path.exists(fpath):
        return jsonify({"error": f"Pipeline '{pipeline_id}' not found"}), 404
    with open(fpath) as f:
        data = json.load(f)
    return jsonify(data)


@app.route("/api/pipeline/list", methods=["GET"])
def pipeline_list():
    limit = int(request.args.get("limit", 20))
    files = sorted(
        [f for f in os.listdir(PIPELINE_LOG_DIR) if f.endswith(".json")],
        reverse=True,
    )[:limit]

    summaries = []
    for fname in files:
        fpath = os.path.join(PIPELINE_LOG_DIR, fname)
        try:
            with open(fpath) as f:
                data = json.load(f)
            summaries.append({
                "pipeline_id": data.get("pipeline_id"),
                "started_at": data.get("started_at"),
                "completed": data.get("completed"),
                "service": data.get("parsed_metadata", {}).get("service"),
                "severity": data.get("error_analysis", {}).get("severity_rating"),
                "priority": data.get("recommendation", {}).get("priority"),
                "errors": len(data.get("errors", [])),
            })
        except Exception:
            pass
    return jsonify({"total": len(summaries), "pipelines": summaries})


# ══════════════════════════════════════════════════════════════════════════ #
#  Single-agent debug endpoints                                              #
# ══════════════════════════════════════════════════════════════════════════ #

@app.route("/api/agents/<int:agent_num>/run", methods=["POST"])
def run_single_agent(agent_num: int):
    """
    Debug endpoint: run a single agent with a supplied ctx JSON.
    Body: { "ctx": { ... PipelineContext fields ... } }
    """
    payload = request.get_json(force=True)
    ctx_dict = payload.get("ctx", {})

    ctx = PipelineContext(**{
        k: v for k, v in ctx_dict.items()
        if k in PipelineContext.__dataclass_fields__
    })

    agent_map = {
        1: ("agents.agent1_email_reader", "Agent1EmailReader"),
        2: ("agents.agent2_metadata_parser", "Agent2MetadataParser"),
        3: ("agents.agent3_log_retriever", "Agent3LogRetriever"),
        4: ("agents.agent4_error_analyser", "Agent4ErrorAnalyser"),
        5: ("agents.agent5_code_investigator", "Agent5CodeInvestigator"),
        6: ("agents.agent6_kb_recommender", "Agent6KBRecommender"),
    }

    if agent_num not in agent_map:
        return jsonify({"error": f"Agent {agent_num} does not exist (valid: 1-6)"}), 400

    module_path, class_name = agent_map[agent_num]
    import importlib
    module = importlib.import_module(module_path)
    AgentClass = getattr(module, class_name)

    agent = AgentClass()
    ctx = agent.run(ctx)
    return jsonify(_ctx_summary(ctx))


# ══════════════════════════════════════════════════════════════════════════ #
#  Knowledge Base Management                                                 #
# ══════════════════════════════════════════════════════════════════════════ #

@app.route("/api/kb/list", methods=["GET"])
def kb_list():
    articles = []
    for fpath in _kb_files():
        articles.append({
            "id": os.path.relpath(fpath, KB_PATH),
            "title": os.path.splitext(os.path.basename(fpath))[0].replace("-", " ").replace("_", " ").title(),
            "size_bytes": os.path.getsize(fpath),
            "modified_at": datetime.fromtimestamp(os.path.getmtime(fpath)).isoformat(),
        })
    return jsonify({"total": len(articles), "articles": articles})


@app.route("/api/kb/add", methods=["POST"])
def kb_add():
    """
    Add a new KB article.
    Body: { "title": str, "content": str, "filename": "my-article.md" }
    """
    payload = request.get_json(force=True)
    title = payload.get("title", "untitled")
    content = payload.get("content", "")
    filename = payload.get("filename", f"{title.lower().replace(' ', '-')}.md")

    if not filename.endswith((".md", ".txt")):
        filename += ".md"

    fpath = os.path.join(KB_PATH, filename)
    with open(fpath, "w") as f:
        f.write(f"# {title}\n\n{content}")

    logger.info("KB article added: %s", filename)
    return jsonify({"status": "created", "path": fpath}), 201


# ══════════════════════════════════════════════════════════════════════════ #
#  Webhook receiver (for monitoring systems like PagerDuty / Datadog)        #
# ══════════════════════════════════════════════════════════════════════════ #

@app.route("/api/webhook/alert", methods=["POST"])
def webhook_alert():
    """
    Accepts alert payloads from monitoring tools and triggers the pipeline
    with an injected email-like payload.
    """
    payload = request.get_json(force=True)

    # Normalize to raw_email format
    mock_email = {
        "uid": f"webhook-{datetime.utcnow().timestamp()}",
        "message_id": "<webhook@monitoring>",
        "subject": payload.get("title", payload.get("summary", "ERROR ALERT")),
        "sender": payload.get("source", "monitoring@system"),
        "body": json.dumps(payload, indent=2),
        "received_at": datetime.utcnow().isoformat(),
        "raw_headers": {},
    }

    thread = threading.Thread(target=_run_pipeline_bg, args=(mock_email,), daemon=True)
    thread.start()

    return jsonify({"status": "accepted", "message": "Pipeline triggered via webhook."}), 202


# ══════════════════════════════════════════════════════════════════════════ #
#  Helpers                                                                   #
# ══════════════════════════════════════════════════════════════════════════ #

def _run_pipeline_bg(initial_email=None):
    try:
        orchestrator = PipelineOrchestrator()
        orchestrator.run(initial_email=initial_email)
    except Exception as e:
        logger.exception("Background pipeline failed: %s", e)


def _ctx_summary(ctx: PipelineContext) -> dict:
    return {
        "pipeline_id": ctx.pipeline_id,
        "started_at": ctx.started_at,
        "completed": ctx.completed,
        "current_agent": ctx.current_agent,
        "errors": ctx.errors,
        "service": ctx.parsed_metadata.get("service", ""),
        "severity": ctx.error_analysis.get("severity_rating"),
        "priority": ctx.recommendation.get("priority"),
        "is_new_error": ctx.recommendation.get("is_new_error"),
        "summary": ctx.recommendation.get("summary", ""),
        "notifications": ctx.notification_results,
        "action_items": ctx.recommendation.get("action_items", []),
    }


def _kb_files():
    result = []
    for root, _, files in os.walk(KB_PATH):
        for fname in files:
            if fname.endswith((".md", ".txt", ".json")):
                result.append(os.path.join(root, fname))
    return result


def _default_mock_email() -> dict:
    return {
        "uid": "mock-demo-001",
        "message_id": "<demo@mock.test>",
        "subject": "ERROR ALERT: PaymentService - Database ConnectionTimeout in Production",
        "sender": "monitoring@yourcompany.com",
        "received_at": datetime.utcnow().isoformat(),
        "raw_headers": {},
        "body": """
ALERT: Critical Error Detected
================================
Service    : payment-service
Environment: production
Host       : prod-pod-payment-7d9f8c-xk2z4
Region     : us-east-1
Namespace  : payments
Trace-ID   : 4bf92f3577b34da6a3ce929d0e0e4736
Timestamp  : 2025-01-15T14:30:45Z
Severity   : CRITICAL

Error Type : DatabaseConnectionTimeout
Error Code : 503
Message    : Connection to PostgreSQL pool timed out after 30000ms.
             Pool utilization: 50/50 connections active.
             Waiting queue: 847 requests

Stack Trace:
  File "services/payment/db.py", line 87, in get_connection
    raise ConnectionTimeout(f"Pool exhausted after {timeout}ms")
  File "services/payment/processor.py", line 142, in process_payment
    conn = await db.get_connection()
  File "api/handlers.py", line 56, in handle_payment_request
    result = await processor.process_payment(data)

Log Path: /var/log/payment-service/payment-service.log
Repo     : github.com/yourorg/payment-service
Branch   : main

Please investigate immediately.
""".strip(),
    }


# ══════════════════════════════════════════════════════════════════════════ #
#  Auto-polling scheduler (runs when PIPELINE_MODE=auto)                     #
# ══════════════════════════════════════════════════════════════════════════ #

def start_auto_polling():
    import schedule
    import time

    def poll():
        logger.info("Auto-poll: checking for new error emails...")
        try:
            orchestrator = PipelineOrchestrator()
            orchestrator.run()
        except Exception as e:
            logger.error("Auto-poll pipeline error: %s", e)

    schedule.every(config.AGENT_POLL_INTERVAL).seconds.do(poll)
    logger.info("Auto-polling started — every %ds", config.AGENT_POLL_INTERVAL)

    while True:
        schedule.run_pending()
        time.sleep(5)


# ══════════════════════════════════════════════════════════════════════════ #
#  Entrypoint                                                                #
# ══════════════════════════════════════════════════════════════════════════ #

if __name__ == "__main__":
    if config.PIPELINE_MODE == "auto":
        poll_thread = threading.Thread(target=start_auto_polling, daemon=True)
        poll_thread.start()

    logger.info("Starting Devin AI Multi-Agent System on port %d", config.FLASK_PORT)
    app.run(host="0.0.0.0", port=config.FLASK_PORT, debug=(config.FLASK_ENV == "development"))
