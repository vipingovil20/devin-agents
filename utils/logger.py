"""
utils/logger.py - Centralized structured logger for all agents
"""

import logging
import os
import sys
from datetime import datetime

LOG_DIR = "./logs/agent_runs"
os.makedirs(LOG_DIR, exist_ok=True)


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    logger.setLevel(logging.DEBUG)

    fmt = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)-30s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Console handler
    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(fmt)
    logger.addHandler(ch)

    # File handler (daily rotate)
    today = datetime.utcnow().strftime("%Y-%m-%d")
    fh = logging.FileHandler(os.path.join(LOG_DIR, f"agents_{today}.log"))
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    return logger
