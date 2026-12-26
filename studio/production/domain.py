import re
from dataclasses import dataclass, replace
from enum import StrEnum

from studio.errors import Problem


class State(StrEnum):
    QUEUED = "Queued"
    RENDERING = "Rendering"
    VERIFYING = "Verifying"
    COMPLETED = "Completed"
    FAILED = "Failed"


NEXT = {State.QUEUED: State.RENDERING, State.RENDERING: State.VERIFYING, State.VERIFYING: State.COMPLETED}


def validate_key(key: str):
    if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}", key):
        raise Problem(
            "BAD_INPUT",
            "Ключ повтора должен содержать 1–128 букв ASCII, цифр или знаков ._-.",
            field="/key",
            stage="register",
        )


@dataclass(frozen=True)
class Job:
    id: str
    key: str
    plan_sha: str
    state: State = State.QUEUED
    version: int = 0
    code: str | None = None
    stage: str | None = None
    receipt_sha: str | None = None
    video_sha: str | None = None

    def match(self, sha):
        if self.plan_sha != sha:
            raise Problem(
                "KEY_CONFLICT",
                "Этим ключом уже зарегистрирован другой план.",
                stage="register",
                exit_code=3,
                field="/key",
                job=self.id,
            )
        return self

    def advance(
        self,
        target: State,
        *,
        error: Problem | None = None,
        receipt: dict | None = None,
        receipt_sha: str | None = None,
    ):
        if self.state not in NEXT or (target != State.FAILED and NEXT[self.state] != target):
            raise ValueError(f"Forbidden transition {self.state} -> {target}")
        if (target == State.FAILED) != bool(error):
            raise ValueError("A failure needs an explicit reason")
        if target == State.COMPLETED and (
            not receipt
            or receipt.get("jobId") != self.id
            or receipt.get("planDigest") != self.plan_sha
            or receipt.get("checks", {}).get("automatic") != "passed"
            or not re.fullmatch("[0-9a-f]{64}", receipt.get("videoDigest", ""))
            or not receipt_sha
        ):
            raise ValueError("Missing or mismatched verification proof")
        return replace(
            self,
            state=target,
            version=self.version + 1,
            code=error.code if error else None,
            stage=error.stage if error else None,
            receipt_sha=receipt_sha,
            video_sha=receipt["videoDigest"] if receipt else None,
        )
