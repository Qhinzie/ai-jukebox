"""Logging setup with credential redaction.

Every log record that passes through the app handler has credential-looking
values (Authorization headers, api_key/token/secret/password fields) replaced
with [REDACTED] before it is written.
"""
from __future__ import annotations

import logging
import sys

from config import redact

LOGGER_NAME = "jukebox"


class RedactingFilter(logging.Filter):
    """Rewrite the record's message in place if it contains credential patterns."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
            fixed = redact(message)
            if fixed != message:
                record.msg = fixed
                record.args = ()
        except Exception:  # never let redaction break logging itself
            pass
        return True


_setup_done = False


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    """Configure the app root logger once; safe to call repeatedly."""
    global _setup_done
    root = logging.getLogger()
    if not _setup_done:
        handler = logging.StreamHandler(sys.stderr)
        handler.addFilter(RedactingFilter())
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s: %(message)s"
        ))
        root.addHandler(handler)
        _setup_done = True
    root.setLevel(level)
    return logging.getLogger(LOGGER_NAME)


def get_logger(name: str = "") -> logging.Logger:
    return logging.getLogger(f"{LOGGER_NAME}.{name}" if name else LOGGER_NAME)
