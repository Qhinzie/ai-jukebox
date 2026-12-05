"""Shared error type for every class-service failure."""


class AppError(Exception):
    """Application-level service error.

    Attributes:
        code: stable machine-readable code (e.g. "service_timeout").
        user_message: plain-language message safe to show end users and to
            send to the browser (no credentials, no internal detail).
        retryable: whether retrying the same job can plausibly succeed.
        detail: technical context for logs only. Always redacted; never
            included in API error payloads sent to the browser.
    """

    def __init__(self, code: str, user_message: str, retryable: bool = True,
                 detail: str | None = None):
        super().__init__(user_message)
        self.code = code
        self.user_message = user_message
        self.retryable = bool(retryable)
        self.detail = detail or user_message

    def to_dict(self) -> dict:
        """JSON-safe shape for API error envelopes (no detail)."""
        return {
            "code": self.code,
            "user_message": self.user_message,
            "retryable": self.retryable,
        }
