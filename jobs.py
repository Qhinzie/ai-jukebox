"""Background job system for the AI Jukebox.

Contract (docs/contract.md): every job carries
  id, type, status (queued|running|succeeded|failed), stage (short
  user-facing label), note (progress detail), error {code, user_message,
  retryable}, result, created_at, started_at, finished_at, attempts.

Concurrency: jobs run on a small worker pool (default 1) consuming a FIFO
queue, so the shared class GPU never runs two music generations at once —
extra jobs wait in the queue and the queue is re-driven by retry().
"""
from __future__ import annotations

import queue
import threading
import time
import uuid
from typing import Callable

from config import redact, settings
from logging_conf import get_logger
from services.errors import AppError

logger = get_logger("jobs")


class JobNotRetryable(Exception):
    """Raised when retry() is called on a job that has not failed."""


class Job:
    __slots__ = (
        "id", "type", "params", "status", "stage", "note", "error", "result",
        "created_at", "started_at", "finished_at", "attempts",
    )

    def __init__(self, job_type: str, params: dict, stage: str = "Queued",
                 note: str = "Waiting for a worker") -> None:
        self.id = uuid.uuid4().hex
        self.type = job_type
        self.params = dict(params)
        self.status = "queued"
        self.stage = stage
        self.note = note
        self.error: dict | None = None
        self.result: dict | None = None
        self.created_at = time.time()
        self.started_at: float | None = None
        self.finished_at: float | None = None
        self.attempts = 1

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "type": self.type,
            "status": self.status,
            "stage": self.stage,
            "note": self.note,
            "error": self.error,
            "result": self.result,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "attempts": self.attempts,
        }


class JobManager:
    def __init__(self, handlers: dict | None = None,
                 workers: int | None = None) -> None:
        self._handlers: dict[str, Callable] = dict(handlers or {})
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._queue: queue.Queue = queue.Queue()
        count = workers or settings.max_concurrent_music_jobs
        for _ in range(max(1, count)):
            worker = threading.Thread(target=self._worker_loop, daemon=True)
            worker.start()
        logger.info("job manager started with %d worker(s)", max(1, count))

    def register(self, job_type: str, handler) -> None:
        self._handlers[job_type] = handler

    # --- API -----------------------------------------------------------------

    def create(self, job_type: str, params: dict,
               stage: str = "Queued", note: str = "Waiting for a worker") -> Job:
        job = Job(job_type, params, stage=stage, note=note)
        with self._lock:
            self._jobs[job.id] = job
            self._queue.put(job.id)
        return job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def list(self) -> list[dict]:
        """Snapshots of every known job, newest first (for UI re-attach)."""
        with self._lock:
            jobs = sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)
            return [j.to_dict() for j in jobs]

    def retry(self, job_id: str) -> Job:
        """Re-queue a failed job with its original params (new attempt)."""
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise KeyError(job_id)
            if job.status != "failed":
                raise JobNotRetryable(job.status)
            job.status = "queued"
            job.started_at = None
            job.finished_at = None
            job.error = None
            job.result = None
            job.stage = "Queued"
            job.note = "Queued again — waiting for a worker"
            job.attempts += 1
            self._queue.put(job.id)
            return job

    # --- worker ----------------------------------------------------------------

    def _worker_loop(self) -> None:
        while True:
            job_id = self._queue.get()
            with self._lock:
                job = self._jobs.get(job_id)
                if job is None or job.status != "queued":
                    continue
                job.status = "running"
                job.started_at = time.time()
            self._run(job)

    def _run(self, job: Job) -> None:
        handler = self._handlers.get(job.type)
        try:
            if handler is None:
                raise AppError(
                    "unknown_job_type",
                    "This job type is not registered on the server.",
                    retryable=False,
                    detail=f"no handler for job type {job.type!r}",
                )
            result = handler(job)
            job.status = "succeeded"
            job.result = result if isinstance(result, dict) else {"ok": result}
            job.note = "Done"
            logger.info("job %s (%s) succeeded", job.id[:8], job.type)
        except AppError as exc:
            job.status = "failed"
            job.error = exc.to_dict()
            job.note = exc.user_message
            logger.warning(
                "job %s (%s) failed: code=%s retryable=%s detail=%s",
                job.id[:8], job.type, exc.code, exc.retryable, redact(exc.detail))
        except Exception as exc:  # noqa: BLE001 — never let a job kill the worker
            job.status = "failed"
            job.error = {
                "code": "internal_error",
                "user_message": "Something unexpected went wrong while generating. Try again.",
                "retryable": True,
            }
            job.note = job.error["user_message"]
            logger.exception("job %s (%s) crashed: %s",
                             job.id[:8], job.type, redact(str(exc)))
        finally:
            job.finished_at = time.time()
