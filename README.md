# Devin AI — 6-Agent Error Analysis Pipeline

An end-to-end, sequential multi-agent system that automatically reads error alert emails, retrieves logs, analyses root causes, investigates code, queries a knowledge base, and sends recommendations via Email, Slack, and Microsoft Teams.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                     EMAIL / MONITORING ALERT                        │
└───────────────────────────┬─────────────────────────────────────────┘
                            │
                    ┌───────▼────────┐
                    │   AGENT 1      │
                    │  Email Reader  │  ← IMAP / Webhook
                    │                │
                    └───────┬────────┘
                            │ ctx.raw_email
                    ┌───────▼────────┐
                    │   AGENT 2      │
                    │  Metadata      │  ← LLM extracts: service, env,
                    │  Parser        │    error_type, trace_id, host…
                    └───────┬────────┘
                            │ ctx.parsed_metadata
                    ┌───────▼────────┐
                    │   AGENT 3      │
                    │  Log Retriever │  ← local / S3 / Azure / GCS
                    │                │
                    └───────┬────────┘
                            │ ctx.retrieved_logs
                    ┌───────▼────────┐
                    │   AGENT 4      │
                    │  Error         │  ← LLM: root-cause, pattern,
                    │  Analyser      │    severity, blast-radius…
                    └───────┬────────┘
                            │ ctx.error_analysis
                    ┌───────▼────────┐
                    │   AGENT 5      │
                    │  Code          │  ← reads repo files, LLM finds
                    │  Investigator  │    bug location + fix hint
                    └───────┬────────┘
                            │ ctx.code_investigation
                    ┌───────▼────────────────────┐
                    │          AGENT 6            │
                    │  KB Reader + Recommender    │
                    │  Pass A: KB Lookup          │  ← scan knowledge_base/
                    │  Pass B: Recommendation     │  ← is_new? action plan
                    │  Pass C: Notify             │  ← Email + Slack + Teams
                    └─────────────────────────────┘
```

---

## Quick Start

### 1. Clone & Configure

```bash
git clone <your-repo>
cd devin-ai-multi-agent-error-pipeline

cp .env.example .env
# Edit .env with your credentials
```

### 2. Install Dependencies

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Run the Flask Server

```bash
python app.py
# Listening on http://0.0.0.0:5050
```

---

## Testing (No Real Credentials Needed)

The `/api/pipeline/run-test` endpoint injects a built-in mock email of a PaymentService DB timeout, bypassing IMAP entirely.

```bash
# Quick smoke test — uses built-in mock email
curl -X POST http://localhost:5050/api/pipeline/run-test \
  -H 'Content-Type: application/json' \
  -d '{}'
```

### Custom Test Email

```bash
curl -X POST http://localhost:5050/api/pipeline/run-test \
  -H 'Content-Type: application/json' \
  -d '{
    "email": {
      "subject": "ERROR ALERT: OrderService - NullPointerException in staging",
      "sender": "alerts@company.com",
      "body": "Service: order-service\nEnvironment: staging\nError: NullPointerException at OrderProcessor.java:142\nSeverity: HIGH\nTrace-ID: abc123\nHost: staging-pod-order-01",
      "received_at": "2025-01-15T10:00:00Z"
    }
  }'
```

### Run Unit Tests

```bash
pytest tests/ -v
```

---

## API Reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/health` | Health check |
| POST | `/api/pipeline/run` | Full pipeline (real IMAP) |
| POST | `/api/pipeline/run-test` | Pipeline with mock email |
| GET | `/api/pipeline/list` | List recent pipeline runs |
| GET | `/api/pipeline/<id>/status` | Get pipeline result by ID |
| POST | `/api/agents/<n>/run` | Run single agent (debug) |
| POST | `/api/webhook/alert` | Webhook from Datadog/PagerDuty |
| GET | `/api/kb/list` | List KB articles |
| POST | `/api/kb/add` | Add new KB article |

---

## Configuring in Devin AI

### Step 1: Open Devin and create a new session
Point it at this repository. Devin will read `devin.toml` for setup instructions.

### Step 2: Set up environment variables
In Devin's secrets/environment panel, add:

```
ANTHROPIC_API_KEY=sk-ant-...
EMAIL_IMAP_USER=alerts@yourcompany.com
EMAIL_IMAP_PASSWORD=your-app-password
EMAIL_SMTP_USER=sender@yourcompany.com
EMAIL_SMTP_PASSWORD=your-app-password
EMAIL_RECIPIENTS=team@yourcompany.com
SLACK_BOT_TOKEN=xoxb-...
SLACK_CHANNEL=#alerts
TEAMS_WEBHOOK_URL=https://...
LOG_STORAGE_LOCAL_PATH=/var/log/your-service
```

### Step 3: Configure Knowledge Base
Drop Markdown runbooks into `knowledge_base/`. Agent 6 auto-loads them:

```
knowledge_base/
├── database-connection-timeout.md   ← included
├── oom-memory-leak.md               ← included
├── your-runbook.md                  ← add yours here
└── kb_index.json                    ← auto-generated (optional)
```

### Step 4: Configure Log Storage
Set `LOG_STORAGE_TYPE` and the corresponding path/credentials:
- **Local**: `LOG_STORAGE_TYPE=local`, `LOG_STORAGE_LOCAL_PATH=/var/log/my-service`
- **S3**: `LOG_STORAGE_TYPE=s3`, `LOG_STORAGE_S3_BUCKET=my-bucket`
- **Azure**: `LOG_STORAGE_TYPE=azure` (implement in `agent3_log_retriever.py`)

### Step 5: Configure Code Repository
Set the `REPO_ROOT` environment variable to point Agent 5 at your codebase:
```
REPO_ROOT=/path/to/your/service/code
```

### Step 6: Start in Auto Mode
```bash
PIPELINE_MODE=auto AGENT_POLL_INTERVAL=60 python app.py
```
Every 60 seconds, Agent 1 polls the mailbox for new error alerts.

---

## Pipeline Mode Options

| Mode | How to trigger | Use case |
|------|---------------|----------|
| `manual` | POST `/api/pipeline/run` | On-demand via CI/CD or dashboard |
| `auto` | Set `PIPELINE_MODE=auto` | Continuous email polling |
| `webhook` | POST `/api/webhook/alert` | Push from Datadog, PagerDuty, Prometheus |

---

## Adding Custom KB Articles

```bash
curl -X POST http://localhost:5050/api/kb/add \
  -H 'Content-Type: application/json' \
  -d '{
    "title": "Redis Cache Miss Spike",
    "filename": "redis-cache-miss.md",
    "content": "## Symptoms\n...\n## Resolution Steps\n1. ..."
  }'
```

Or simply drop `.md` files into the `knowledge_base/` folder.

---

## Project Structure

```
devin-ai-multi-agent-error-pipeline/
├── app.py                          # Flask application + REST API
├── devin.toml                      # Devin AI project configuration
├── requirements.txt
├── .env.example                    # Environment variable template
│
├── agents/
│   ├── agent1_email_reader.py      # IMAP email fetcher
│   ├── agent2_metadata_parser.py   # LLM metadata extractor
│   ├── agent3_log_retriever.py     # Log storage reader
│   ├── agent4_error_analyser.py    # LLM root-cause analyser
│   ├── agent5_code_investigator.py # Code bug locator
│   ├── agent6_kb_recommender.py    # KB + recommender + notifier
│   └── pipeline_orchestrator.py   # Sequential runner
│
├── config/
│   └── settings.py                 # Centralized config loader
│
├── utils/
│   ├── logger.py                   # Structured logger
│   ├── pipeline_context.py         # Shared state dataclass
│   └── llm_client.py               # Claude API wrapper
│
├── knowledge_base/                 # Drop runbook .md files here
│   ├── database-connection-timeout.md
│   └── oom-memory-leak.md
│
├── tests/
│   └── test_pipeline.py            # Full test suite (pytest)
│
└── logs/                           # Auto-created at runtime
    ├── agent_runs/                 # Agent execution logs
    ├── pipeline_runs/              # Per-pipeline JSON snapshots
    ├── application/                # Your service logs (configure path)
    ├── metadata_store.json         # Agent 2 persistence
    └── occurrence_history.json     # Agent 6 new/recurring detection
```

---

## Notifications Format

### Email
Rich HTML report with colour-coded priority, action plan table, code investigation details.

### Slack (Block Kit)
Header with priority + service, fields for severity/owner/ETA, immediate action list.

### Microsoft Teams (MessageCard)
Adaptive card with priority colour, root cause, facts table, action list.

---

## Extending the Pipeline

- **Add a new agent**: Create `agents/agent7_xyz.py`, add it to `PipelineOrchestrator.AGENTS`.
- **Add log storage**: Implement `_from_azure` or `_from_gcs` in `agent3_log_retriever.py`.
- **Add notification channel**: Add a `_send_pagerduty` method in `agent6_kb_recommender.py`.
- **Add KB sources**: Implement a Confluence or Notion reader in `_load_kb_articles`.
