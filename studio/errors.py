from __future__ import annotations


class Problem(Exception):
    """Public diagnostics. Never forward a raw parser or subprocess exception."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        stage: str = "plan",
        field: str = "",
        event: str | None = None,
        exit_code: int = 2,
        job: str | None = None,
    ):
        super().__init__(message)
        self.code, self.message = code, message
        self.stage, self.field, self.event = stage, field or "/", event
        self.exit_code, self.job = exit_code, job

    def public(self) -> dict:
        return {
            "type": "error",
            "stage": self.stage,
            "code": self.code,
            "field": self.field,
            "eventId": self.event,
            "jobId": self.job,
            "message": self.message,
        }


def storage_error(job: str | None = None) -> Problem:
    return Problem(
        "STORAGE_ERROR",
        "Проверьте доступ и свободное место в рабочем каталоге.",
        stage="storage",
        exit_code=5,
        job=job,
    )
