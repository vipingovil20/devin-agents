"""
config.py - Central configuration loader for Devin AI Multi-Agent System
"""

import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    # Flask
    FLASK_ENV = os.getenv("FLASK_ENV", "development")
    FLASK_PORT = int(os.getenv("FLASK_PORT", 5050))
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret")
    LOG_LEVEL = os.getenv("LOG_LEVEL", "DEBUG")

    # Email IMAP (read alerts)
    EMAIL_IMAP_HOST = os.getenv("EMAIL_IMAP_HOST", "imap.gmail.com")
    EMAIL_IMAP_PORT = int(os.getenv("EMAIL_IMAP_PORT", 993))
    EMAIL_IMAP_USER = os.getenv("EMAIL_IMAP_USER", "")
    EMAIL_IMAP_PASSWORD = os.getenv("EMAIL_IMAP_PASSWORD", "")
    EMAIL_IMAP_FOLDER = os.getenv("EMAIL_IMAP_FOLDER", "INBOX")
    EMAIL_SUBJECT_FILTER = os.getenv("EMAIL_SUBJECT_FILTER", "ERROR ALERT")

    # Email SMTP (send recommendations)
    EMAIL_SMTP_HOST = os.getenv("EMAIL_SMTP_HOST", "smtp.gmail.com")
    EMAIL_SMTP_PORT = int(os.getenv("EMAIL_SMTP_PORT", 587))
    EMAIL_SMTP_USER = os.getenv("EMAIL_SMTP_USER", "")
    EMAIL_SMTP_PASSWORD = os.getenv("EMAIL_SMTP_PASSWORD", "")
    EMAIL_RECIPIENTS = [
        r.strip() for r in os.getenv("EMAIL_RECIPIENTS", "").split(",") if r.strip()
    ]

    # Slack
    SLACK_BOT_TOKEN = os.getenv("SLACK_BOT_TOKEN", "")
    SLACK_CHANNEL = os.getenv("SLACK_CHANNEL", "#alerts-recommendations")

    # Teams
    TEAMS_WEBHOOK_URL = os.getenv("TEAMS_WEBHOOK_URL", "")

    # LLM
    ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
    LLM_MODEL = os.getenv("LLM_MODEL", "claude-sonnet-4-20250514")
    LLM_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", 4096))

    # Log Storage
    LOG_STORAGE_TYPE = os.getenv("LOG_STORAGE_TYPE", "local")
    LOG_STORAGE_LOCAL_PATH = os.getenv("LOG_STORAGE_LOCAL_PATH", "./logs/application")
    LOG_STORAGE_S3_BUCKET = os.getenv("LOG_STORAGE_S3_BUCKET", "")
    LOG_STORAGE_S3_REGION = os.getenv("LOG_STORAGE_S3_REGION", "us-east-1")

    # Knowledge Base
    KNOWLEDGE_BASE_PATH = os.getenv("KNOWLEDGE_BASE_PATH", "./knowledge_base")
    KNOWLEDGE_BASE_INDEX_FILE = os.getenv("KNOWLEDGE_BASE_INDEX_FILE", "kb_index.json")

    # Metadata Store
    METADATA_STORE_TYPE = os.getenv("METADATA_STORE_TYPE", "local")
    METADATA_STORE_PATH = os.getenv("METADATA_STORE_PATH", "./logs/metadata_store.json")
    REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

    # Agent Pipeline
    AGENT_POLL_INTERVAL = int(os.getenv("AGENT_POLL_INTERVAL", 60))
    AGENT_MAX_RETRIES = int(os.getenv("AGENT_MAX_RETRIES", 3))
    AGENT_TIMEOUT = int(os.getenv("AGENT_TIMEOUT", 120))
    PIPELINE_MODE = os.getenv("PIPELINE_MODE", "auto")


config = Config()
