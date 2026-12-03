"""The outbox of the fake mailbox service: a draft handed to it with
``outbox`` becomes a job, the same ``Idempotency-Key`` answers the same
job, a draft that waits with a job already answers 409, and a job is read
by its id. A test moves a job on by setting its ``state``. Nothing is
sent."""

from __future__ import annotations

import json
from typing import Any

import httpx

# The time of every job, as the service writes it.
_AT = "2026-11-17T08:00:00+00:00"


class Outbox:
    """The jobs of the fake service, by id, and the keys they were made with."""

    def __init__(self) -> None:
        self.jobs: dict[str, dict[str, Any]] = {}
        self.keys: dict[tuple[str, str], str] = {}
        # Status and code every send is refused with while set, as a grant
        # that does not allow it.
        self.refusal: tuple[int, str] | None = None

    def queued(
        self,
        messages: dict[tuple[str, str], dict[str, Any]],
        account: str,
        draft_id: str,
        request: httpx.Request,
    ) -> httpx.Response:
        """A draft handed to the outbox: its job, made once per key."""
        if self.refusal:
            return _error(*self.refusal, "refused")
        if json.loads(request.content or b"{}").get("outbox") is not True:
            return _error(400, "bad_request", "the fake sends through the outbox")
        key = request.headers.get("Idempotency-Key", "")
        if (account, key) in self.keys:
            return httpx.Response(202, json=self.jobs[self.keys[(account, key)]])
        draft = messages.get((account, draft_id))
        if draft is None or draft["folder_ids"] != ["drafts"]:
            return _error(404, "not_found", "no such draft")
        if any(j["draft_id"] == draft_id for j in self.jobs.values()):
            return _error(409, "conflict", "the draft waits with a job already")
        job = {
            "id": f"job{len(self.jobs) + 1}",
            "account_id": account,
            "user_id": "usr1",
            "operation": "send_draft",
            "draft_id": draft_id,
            "message_id_header": f"<{draft_id}@fake.example>",
            "recipients": [a["email"] for a in draft.get("to", [])],
            "state": "queued",
            "attempts": 0,
            "due_at": _AT,
            "expires_at": _AT,
            "send_at": None,
            "last_error": None,
            "created_at": _AT,
            "finished_at": None,
        }
        self.jobs[job["id"]] = job
        self.keys[(account, key)] = job["id"]
        return httpx.Response(202, json=job)

    def job(self, account: str, job_id: str) -> httpx.Response:
        """One job, as ``get_outbox_job`` answers it."""
        found = self.jobs.get(job_id)
        if found is None or found["account_id"] != account:
            return _error(404, "not_found", "no such job")
        return httpx.Response(200, json=found)


def _error(status: int, code: str, message: str) -> httpx.Response:
    return httpx.Response(status, json={"error": {"code": code, "message": message}})
