"""Shared data types: transcript turns, student directives and judge verdicts."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Literal

from .bank import KeyPoint

StudentMode = Literal["open", "probe", "clarify", "redirect", "check", "convinced",
                      # quiz mode
                      "ask", "praise", "move_on", "skip_ack", "done"]


@dataclass
class JudgeResult:
    """The judge's verdict: exactly the three fields the judge returns, plus parse notes."""

    resolved: bool
    confidence: float
    missing_points: list[str]
    consistent: bool = True          # False when the judge's resolved flag contradicts its missing_points
    notes: list[str] = field(default_factory=list)
    source: str = "llm"              # "llm", or "keyword" for the offline mock judge (can't tell right from wrong)

    def to_public_dict(self) -> dict:
        return {"resolved": self.resolved, "confidence": self.confidence,
                "missing_points": list(self.missing_points)}


@dataclass
class Turn:
    role: Literal["student", "teacher"]
    text: str
    mode: StudentMode | None = None          # student turns: how the reply was steered
    verdict: JudgeResult | None = None       # teacher turns: judge verdict (None if not judged)
    events: list[str] = field(default_factory=list)
    meter_after: int | None = None
    error: str | None = None                 # user-facing error message, if a fallback fired
    errors: dict[str, str] = field(default_factory=dict)  # per-event error messages (judge vs student)
    at: float = field(default_factory=time.time)  # unix timestamp, for message times in the UI

    def to_dict(self) -> dict:
        d = asdict(self)
        d["verdict"] = self.verdict.to_public_dict() if self.verdict else None
        if not d["errors"]:
            d.pop("errors", None)
        return d


def keyword_confirmations(turns: list[Turn]) -> int:
    """How many confirmations came from the offline keyword judge rather than an LLM judge."""
    return sum(1 for t in turns if "confirmed" in t.events and t.verdict is not None
               and t.verdict.source == "keyword")


@dataclass
class Directive:
    """Tells the student how to steer its next reply (decided by the engine from the verdict)."""

    mode: StudentMode
    focus: KeyPoint | None = None   # key point to probe or clarify
    meta: bool = False              # redirect because the teacher tried to break character
    after_failure: bool = False     # judge was unavailable this turn
