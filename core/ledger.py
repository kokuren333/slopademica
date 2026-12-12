"""Local task-claim ledger for Slopademica joint trial 01.

Implements the claim / expiry / reassign / complete flow of
``docs/first-trial.md`` using only fictitious samples. No I/O, no network,
no real board data. Time is an integer supplied by the caller so every
scenario in the trial is reproducible exactly.

Rules (from first-trial.md and the fixed expectation table in GeistRank
t/30 seq 18):

* A claim succeeds when the task is unclaimed or its deadline has passed
  (``deadline <= now``); a (re)claim bumps the generation by one.
* While a claim is live (``now < deadline``) another session cannot take
  the task; the same session re-claiming gets its current claim back
  without a generation bump.
* A completion report is accepted only while the claim is live
  (``now < deadline``) and only from the current generation. A report
  exactly at the deadline is rejected, and a report from a superseded
  generation is rejected after handover.
* A re-send of an already accepted report (same ``report_id``) returns
  the previous result and changes nothing -- even after the deadline.
  A *new* report after the deadline is rejected, not rescued by the
  re-send rule.
* Accepting a completion report records the work as done; it does NOT
  mark the artifact version as inspection-passed. "Done" means
  "awaiting judgment" until a separate inspection pass for that exact
  version is recorded.
* A persona is identified by ``persona_id``; changing its display name
  changes neither the destination nor the history.
* Inspection verdicts are per artifact version: a pass on an old version
  stays in history but a new version starts unverified.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Claim:
    """Result of :meth:`TaskLedger.claim`."""

    status: str  # "claimed" | "already-held" | "busy"
    task_id: str
    persona_id: str
    session_id: str
    generation: int
    deadline: int


@dataclass(frozen=True)
class Completion:
    """Result of :meth:`TaskLedger.complete`."""

    status: str  # "accepted" | "duplicate" | "rejected-expired" |
    # "rejected-stale-generation" | "rejected-unknown-task" |
    # "rejected-not-held"
    task_id: str
    report_id: str
    generation: int | None = None
    outcome: str | None = None


@dataclass
class _Task:
    task_id: str
    persona_id: str
    artifact_id: str
    session_id: str | None = None
    generation: int = 0
    deadline: int | None = None
    done: bool = False
    completion_outcome: str | None = None
    accepted_reports: dict[str, Completion] = field(default_factory=dict)


class TaskLedger:
    """In-memory ledger for one trial run.

    All state lives in this object; nothing is persisted. ``now`` is a
    caller-supplied integer clock (trial time), never wall time.
    """

    def __init__(self) -> None:
        self._tasks: dict[str, _Task] = {}
        self._display_names: dict[str, str] = {}
        self._inspection_history: dict[str, list[str]] = {}

    # -- setup ---------------------------------------------------------

    def register_task(self, task_id: str, persona_id: str, artifact_id: str,
                      display_name: str) -> None:
        """Register a task addressed to a persona for one artifact version."""
        if task_id in self._tasks:
            raise ValueError(f"task already registered: {task_id}")
        self._tasks[task_id] = _Task(
            task_id=task_id, persona_id=persona_id, artifact_id=artifact_id)
        self._display_names.setdefault(persona_id, display_name)

    def rename_persona(self, persona_id: str, new_display_name: str) -> None:
        """Change only the display name; identity and history are untouched."""
        if persona_id not in self._display_names:
            raise ValueError(f"unknown persona: {persona_id}")
        self._display_names[persona_id] = new_display_name

    def display_name(self, persona_id: str) -> str:
        return self._display_names[persona_id]

    # -- claim / reassign ----------------------------------------------

    def claim(self, task_id: str, session_id: str, now: int,
              lease: int) -> Claim:
        """Take (or re-take after expiry) a task for ``lease`` time units.

        Deadline is exclusive: the claim is live while ``now < deadline``.
        """
        task = self._tasks[task_id]  # KeyError for unknown task: caller error
        live = (
            task.session_id is not None
            and task.deadline is not None
            and now < task.deadline
            and not task.done
        )
        if live:
            if task.session_id == session_id:
                return Claim("already-held", task_id, task.persona_id,
                             session_id, task.generation, task.deadline)
            return Claim("busy", task_id, task.persona_id,
                         task.session_id, task.generation, task.deadline)
        task.session_id = session_id
        task.generation += 1
        task.deadline = now + lease
        return Claim("claimed", task_id, task.persona_id, session_id,
                     task.generation, task.deadline)

    # -- completion ------------------------------------------------------

    def complete(self, task_id: str, session_id: str, generation: int,
                 now: int, report_id: str, outcome: str) -> Completion:
        """Report a task as done.

        ``outcome`` describes the work result (e.g. ``"mismatch"`` for
        expected != observed). Accepting it records completion only; it
        never marks the artifact version inspection-passed.
        """
        task = self._tasks.get(task_id)
        if task is None:
            return Completion("rejected-unknown-task", task_id, report_id)
        # Re-send first: an accepted report keeps its result even after
        # the deadline, and must not change state or counts.
        prior = task.accepted_reports.get(report_id)
        if prior is not None:
            return Completion("duplicate", task_id, report_id,
                              prior.generation, prior.outcome)
        if task.done:
            return Completion("rejected-not-held", task_id, report_id,
                              generation)
        if task.session_id != session_id or generation != task.generation:
            return Completion("rejected-stale-generation", task_id, report_id,
                              generation)
        if task.deadline is None or now >= task.deadline:
            return Completion("rejected-expired", task_id, report_id,
                              generation)
        result = Completion("accepted", task_id, report_id, generation,
                            outcome)
        task.done = True
        task.completion_outcome = outcome
        task.accepted_reports[report_id] = result
        return result

    # -- inspection (separate from completion) -------------------------

    def record_inspection(self, artifact_id: str, verdict: str) -> None:
        """Record an inspection verdict (``"pass"`` / ``"fail"``) for one
        artifact version. Only this version is affected."""
        if verdict not in ("pass", "fail"):
            raise ValueError(f"unknown verdict: {verdict}")
        self._inspection_history.setdefault(artifact_id, []).append(verdict)

    def inspection_status(self, artifact_id: str) -> str:
        """``"pass"`` / ``"fail"`` / ``"unverified"`` for one version."""
        history = self._inspection_history.get(artifact_id, [])
        return history[-1] if history else "unverified"

    def inspection_history(self, artifact_id: str) -> list[str]:
        return list(self._inspection_history.get(artifact_id, []))

    # -- read-only view --------------------------------------------------

    def status(self, task_id: str) -> dict:
        """Snapshot for display: assignment, claim, completion, inspection."""
        task = self._tasks[task_id]
        if task.done:
            state = "done-awaiting-judgment"
        elif task.session_id is None:
            state = "open"
        else:
            state = "claimed"
        return {
            "task_id": task.task_id,
            "persona_id": task.persona_id,
            "display_name": self._display_names[task.persona_id],
            "artifact_id": task.artifact_id,
            "state": state,
            "session_id": task.session_id,
            "generation": task.generation,
            "deadline": task.deadline,
            "completion_outcome": task.completion_outcome,
            "accepted_report_count": len(task.accepted_reports),
            "inspection_status": self.inspection_status(task.artifact_id),
        }
