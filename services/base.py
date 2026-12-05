"""Shared HTTP client base for the class service clients.

Retry policy (per the Area 1 contract):
  - up to 2 retries with exponential backoff, and ONLY for:
      timeouts, connection errors, HTTP 429, HTTP 5xx
  - never retries other 4xx responses (permanent rejections)
Every failure is mapped to an AppError with code, plain-language
user_message, retryable, and a redacted technical detail for logs.
"""
from __future__ import annotations

import time

import requests

from config import redact, settings
from logging_conf import get_logger
from services.errors import AppError

MAX_ATTEMPTS = 3  # 1 request + up to 2 retries
BACKOFF_BASE = 1.5  # seconds; sleeps 1.5 then 3.0 between attempts
RETRYABLE_HTTP = {429, 500, 502, 503, 504}


class BaseClient:
    """Thin, retrying HTTP client used by every service client.

    Subclasses provide: `name` (log label), `service_label` (plain-language
    service description used in user-facing messages) and `messages` (dict
    of user_message templates per error kind).
    """

    name = "service"
    service_label = "the service"
    messages: dict[str, str] = {}

    def __init__(self, *, base_url: str, timeout: float) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.logger = get_logger(f"client.{self.name}")

    # --- public helpers -------------------------------------------------------

    def _msg(self, key: str) -> str:
        return self.messages.get(key, "The service failed. Try again.")

    def _error(self, code: str, msg_key: str, *, retryable: bool = True,
               detail: str | None = None) -> AppError:
        return AppError(code, self._msg(msg_key), retryable, detail)

    # --- request plumbing -----------------------------------------------------

    def _request(self, method: str, path: str, *, json_body: dict | None = None,
                 headers: dict | None = None, timeout: float | None = None):
        """One request with the retry policy above. Returns the response on
        success (2xx), raises AppError otherwise."""
        url = self.base_url + (path if path.startswith("/") else "/" + path)
        req_headers = {"Authorization": f"Bearer {settings.class_api_key}"}
        if headers:
            req_headers.update(headers)
        effective_timeout = timeout or self.timeout

        last_error: AppError | None = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            started = time.monotonic()
            try:
                resp = requests.request(
                    method, url, json=json_body, headers=req_headers,
                    timeout=effective_timeout,
                )
            except requests.Timeout as exc:
                last_error = self._error(
                    "service_timeout", "timeout", retryable=True,
                    detail=f"{method} {path} timed out after {effective_timeout}s",
                )
                self._log_retry(attempt, exc)
                continue
            except requests.ConnectionError as exc:
                last_error = self._error(
                    "service_unreachable", "unreachable", retryable=True,
                    detail=f"{method} {path} connection error: {redact(str(exc))}",
                )
                self._log_retry(attempt, exc)
                continue
            except requests.RequestException as exc:
                last_error = self._error(
                    "request_failed", "unreachable", retryable=True,
                    detail=f"{method} {path} failed: {redact(str(exc))}",
                )
                self._log_retry(attempt, exc)
                continue

            latency = time.monotonic() - started
            status = resp.status_code

            if status in RETRYABLE_HTTP and attempt < MAX_ATTEMPTS:
                redacted_body = redact(resp.text[:300]) if resp.text else ""
                last_error = self._error(
                    "rate_limited" if status == 429 else "service_error",
                    "busy" if status == 429 else "http_error",
                    retryable=True,
                    detail=f"{method} {path} HTTP {status}: {redacted_body}",
                )
                self.logger.warning(
                    "%s %s HTTP %s (attempt %d/%d), retrying in %.1fs",
                    method, path, status, attempt, MAX_ATTEMPTS,
                    BACKOFF_BASE * (2 ** (attempt - 1)),
                )
                time.sleep(BACKOFF_BASE * (2 ** (attempt - 1)))
                continue

            if status == 429:
                raise last_error or self._error(
                    "rate_limited", "busy", retryable=True,
                    detail=f"{method} {path} HTTP 429 after {latency:.1f}s",
                )
            if status >= 500:
                raise self._error(
                    "service_error", "http_error", retryable=True,
                    detail=f"{method} {path} HTTP {status}: {redact(resp.text[:300])}",
                )
            if status >= 400:
                raise self._error(
                    "request_rejected", "bad_request", retryable=False,
                    detail=f"{method} {path} HTTP {status}: {redact(resp.text[:300])}",
                )

            self.logger.debug(
                "%s %s -> %s in %.1fs (attempt %d/%d)",
                method, path, status, latency, attempt, MAX_ATTEMPTS,
            )
            return resp

        if last_error is not None:
            raise last_error
        raise AppError("service_error", self._msg("http_error"), retryable=True,
                       detail=f"{method} {path} failed without a recorded cause")

    def _log_retry(self, attempt: int, exc: Exception) -> None:
        if attempt < MAX_ATTEMPTS:
            self.logger.warning(
                "%s (%s, attempt %d/%d), retrying in %.1fs",
                self.name, redact(str(exc)), attempt, MAX_ATTEMPTS,
                BACKOFF_BASE * (2 ** (attempt - 1)),
            )

    def _sleep(self, attempt: int) -> None:
        time.sleep(BACKOFF_BASE * (2 ** (attempt - 1)))

    # --- response helpers ------------------------------------------------------

    def _json_dict(self, resp, what: str) -> dict:
        """Parse a JSON object response or raise an invalid-response error."""
        try:
            data = resp.json()
        except ValueError as exc:
            raise self._error(
                "invalid_response", "bad_response", retryable=False,
                detail=f"{what} was not JSON: {redact(resp.text[:200])}",
            ) from exc
        if not isinstance(data, dict):
            raise self._error(
                "invalid_response", "bad_response", retryable=False,
                detail=f"{what} JSON was not an object",
            )
        return data

    def _reachable(self, path: str, *, auth: bool = True, timeout: float = 10,
                   accept: tuple = (200, 401, 403)) -> bool:
        """Cheap reachability probe: any HTTP answer (even auth errors) means
        the service is up. Never raises."""
        try:
            headers = {"Authorization": f"Bearer {settings.class_api_key}"} if auth else None
            resp = requests.get(self.base_url + path, headers=headers, timeout=timeout)
            return resp.status_code in accept
        except requests.RequestException:
            return False
