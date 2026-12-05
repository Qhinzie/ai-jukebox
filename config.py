"""Application configuration.

Loads `.env` (repo root) into the environment on import, then exposes typed
settings. Required variables are validated on import: the app fails fast with
a message that NAMES the missing variables and never shows their values.

Credentials are only ever read through `settings` in this module — other
modules must not read the API key from the environment themselves.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# Variables the app cannot run without. Missing or placeholder values abort
# startup with a message naming exactly these.
REQUIRED_VARS = [
    "CLASS_API_KEY",
    "QWEN_BASE_URL",
    "FLUX_BASE_URL",
    "ACESTEP_BASE_URL",
    "TTS_BASE_URL",
    "QWEN_MODEL_ID",
    "FLUX_MODEL_ID",
    "TTS_MODEL_ID",
]

# Values that mean "not really configured" (see .env.example).
_PLACEHOLDER = {"", "CHANGE_ME", "changeme", "xxx", "xxxx", "your-key", "your_key"}


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader: KEY=VALUE lines, '#' comments, optional quotes.

    Never overrides a variable already present in the real environment
    (real env wins over .env).
    """
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv(BASE_DIR / ".env")


def _get(name: str, default="") -> str:
    return os.environ.get(name, default)


class Settings:
    """Read-only view of the app configuration."""

    def __init__(self) -> None:
        # credentials (never log, never print, never expose to the browser)
        self.class_api_key: str = _get("CLASS_API_KEY")
        # service endpoints
        self.qwen_base_url: str = _get("QWEN_BASE_URL")
        self.flux_base_url: str = _get("FLUX_BASE_URL")
        self.acestep_base_url: str = _get("ACESTEP_BASE_URL")
        self.tts_base_url: str = _get("TTS_BASE_URL")
        # model ids
        self.qwen_model_id: str = _get("QWEN_MODEL_ID")
        self.flux_model_id: str = _get("FLUX_MODEL_ID")
        self.tts_model_id: str = _get("TTS_MODEL_ID")
        # timeouts (seconds) — music is slow, keep these generous
        self.qwen_timeout: float = float(_get("QWEN_TIMEOUT", "240"))
        self.flux_timeout: float = float(_get("FLUX_TIMEOUT", "300"))
        self.acestep_release_timeout: float = float(_get("ACESTEP_RELEASE_TIMEOUT", "60"))
        self.acestep_poll_timeout: float = float(_get("ACESTEP_POLL_TIMEOUT", "900"))
        self.acestep_download_timeout: float = float(_get("ACESTEP_DOWNLOAD_TIMEOUT", "120"))
        self.chatterbox_timeout: float = float(_get("CHATTERBOX_TIMEOUT", "240"))
        # DJ commentary (Area 4)
        self.dj_max_tokens: int = int(_get("DJ_MAX_TOKENS", "600"))
        self.dj_temperature: float = float(_get("DJ_TEMPERATURE", "0.9"))
        self.dj_max_words: int = int(_get("DJ_MAX_WORDS", "45"))
        # server
        self.host: str = _get("JUKEBOX_HOST", "127.0.0.1")
        self.port: int = int(_get("JUKEBOX_PORT", "5000"))
        # jobs
        self.max_concurrent_music_jobs: int = max(1, int(_get("MAX_CONCURRENT_MUSIC_JOBS", "1")))
        # developer-only test hooks (fake failing job for the smoke test)
        self.enable_test_hooks: bool = _get("ENABLE_TEST_HOOKS", "0").strip().lower() in ("1", "true", "yes")

    def validate(self) -> None:
        """Raise RuntimeError naming each missing/placeholder required variable."""
        missing = [
            name for name in REQUIRED_VARS
            if _get(name).strip().lower() in _PLACEHOLDER
        ]
        if missing:
            raise RuntimeError(
                "Missing or unset required configuration variable(s): "
                + ", ".join(missing)
                + ". Copy .env.example to .env and fill the values from "
                "class-endpoints.txt (never commit the real .env)."
            )


settings = Settings()
settings.validate()


# --- Redaction ---------------------------------------------------------------

# Credential-looking patterns, matched case-insensitively. Values are replaced,
# keys/field names are kept so logs stay useful.
_REDACT_PATTERNS = [
    (re.compile(r"(Authorization\s*[:=]\s*Bearer\s+)\S+", re.I), r"\1[REDACTED]"),
    (re.compile(r"(\b(?:api[_-]?key|apikey|token|secret|password|authorization)\b\s*[:=]\s*)(\S+)", re.I), r"\1[REDACTED]"),
    (re.compile(r"(\"?(?:api[_-]?key|token|secret|password)\"?\s*:\s*\"?)[^\"\s,}]+", re.I), r"\1[REDACTED]"),
]


def redact(text: str) -> str:
    """Replace credential values in a string with [REDACTED].

    The class key itself is only redacted when it appears in a
    credential-looking context (the key value is short and would otherwise
    over-redact normal prose, e.g. the course number).
    """
    if not isinstance(text, str):
        return text
    out = text
    for pattern, replacement in _REDACT_PATTERNS:
        out = pattern.sub(replacement, out)
    return out


class SettingsError(Exception):
    """Raised when configuration is unusable at runtime (never contains values)."""
