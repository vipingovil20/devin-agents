"""
agents/agent1_email_reader.py
════════════════════════════════════════════════════════════════
AGENT 1 — Email Alert Reader
════════════════════════════════════════════════════════════════
Responsibility:
  • Connect to the configured IMAP mailbox.
  • Fetch unread emails whose subject matches the ERROR ALERT filter.
  • Populate ctx.raw_email with the full email payload.
  • Mark the email as read (seen) after successful capture.
════════════════════════════════════════════════════════════════
"""

from __future__ import annotations
import imaplib
import email
import re
from datetime import datetime
from typing import Optional
from config.settings import config
from utils.logger import get_logger
from utils.pipeline_context import PipelineContext

logger = get_logger("Agent1.EmailReader")


class Agent1EmailReader:
    NAME = "Agent1.EmailReader"

    # ------------------------------------------------------------------ #
    #  Public entry point                                                  #
    # ------------------------------------------------------------------ #
    def run(self, ctx: PipelineContext) -> PipelineContext:
        logger.info("▶ Agent 1 started — reading error email alerts")
        ctx.current_agent = 1

        try:
            mail_data = self._fetch_latest_alert_email()
            if not mail_data:
                ctx.add_error(1, "No unread error-alert email found in mailbox.")
                logger.warning("No matching emails found.")
                return ctx

            ctx.raw_email = mail_data
            logger.info(
                "✔ Agent 1 done | subject=%s | sender=%s | uid=%s",
                mail_data.get("subject"),
                mail_data.get("sender"),
                mail_data.get("uid"),
            )

        except Exception as exc:
            ctx.add_error(1, str(exc))
            logger.exception("Agent 1 failed: %s", exc)

        return ctx

    # ------------------------------------------------------------------ #
    #  IMAP helpers                                                        #
    # ------------------------------------------------------------------ #
    def _fetch_latest_alert_email(self) -> Optional[dict]:
        logger.debug(
            "Connecting to IMAP %s:%s as %s",
            config.EMAIL_IMAP_HOST,
            config.EMAIL_IMAP_PORT,
            config.EMAIL_IMAP_USER,
        )

        with imaplib.IMAP4_SSL(config.EMAIL_IMAP_HOST, config.EMAIL_IMAP_PORT) as imap:
            imap.login(config.EMAIL_IMAP_USER, config.EMAIL_IMAP_PASSWORD)
            imap.select(config.EMAIL_IMAP_FOLDER)

            # Search for UNSEEN emails matching the subject filter
            search_term = config.EMAIL_SUBJECT_FILTER
            status, data = imap.search(None, f'(UNSEEN SUBJECT "{search_term}")')

            if status != "OK" or not data[0]:
                return None

            # Take the most recent (last) matching email
            uid_list = data[0].split()
            target_uid = uid_list[-1]
            logger.debug("Found %d matching emails, processing UID=%s", len(uid_list), target_uid.decode())

            # Fetch full email
            status, msg_data = imap.fetch(target_uid, "(RFC822)")
            if status != "OK":
                logger.error("Failed to fetch email UID %s", target_uid)
                return None

            raw_msg = msg_data[0][1]
            parsed = email.message_from_bytes(raw_msg)

            # Mark as SEEN
            imap.store(target_uid, "+FLAGS", "\\Seen")

            return self._extract_email_fields(parsed, target_uid.decode())

    def _extract_email_fields(self, msg: email.message.Message, uid: str) -> dict:
        """Extract all useful fields from an email.Message object."""
        subject = self._decode_header(msg.get("Subject", ""))
        sender = self._decode_header(msg.get("From", ""))
        date_str = msg.get("Date", "")
        message_id = msg.get("Message-ID", "")

        # Parse body (prefer plain-text)
        body = ""
        if msg.is_multipart():
            for part in msg.walk():
                ct = part.get_content_type()
                if ct == "text/plain":
                    charset = part.get_content_charset() or "utf-8"
                    body = part.get_payload(decode=True).decode(charset, errors="replace")
                    break
        else:
            charset = msg.get_content_charset() or "utf-8"
            body = msg.get_payload(decode=True).decode(charset, errors="replace")

        # Try to parse received_at
        try:
            from email.utils import parsedate_to_datetime
            received_at = parsedate_to_datetime(date_str).isoformat()
        except Exception:
            received_at = datetime.utcnow().isoformat()

        return {
            "uid": uid,
            "message_id": message_id,
            "subject": subject,
            "sender": sender,
            "body": body.strip(),
            "received_at": received_at,
            "raw_headers": dict(msg.items()),
        }

    @staticmethod
    def _decode_header(value: str) -> str:
        from email.header import decode_header
        parts = []
        for encoded, charset in decode_header(value):
            if isinstance(encoded, bytes):
                parts.append(encoded.decode(charset or "utf-8", errors="replace"))
            else:
                parts.append(encoded)
        return " ".join(parts)
