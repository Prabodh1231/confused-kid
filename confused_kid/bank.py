"""Loading and validating the misconception bank (data/misconceptions.json)."""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from pathlib import Path

DEFAULT_BANK_PATH = Path(__file__).resolve().parent.parent / "data" / "misconceptions.json"

_REQUIRED_FIELDS = (
    "id", "subject", "concept", "teach_prompt", "misconception", "belief_detail",
    "correct_idea", "key_points", "opening_line", "check_question", "convinced_line", "keywords",
)


class BankError(ValueError):
    """Raised when the misconception bank is malformed."""


@dataclass(frozen=True)
class KeyPoint:
    id: str
    text: str
    probe: str
    mock_keywords: tuple[str, ...]


@dataclass(frozen=True)
class Misconception:
    id: str
    subject: str
    concept: str
    teach_prompt: str
    misconception: str
    belief_detail: str
    correct_idea: str
    key_points: tuple[KeyPoint, ...]
    opening_line: str
    check_question: str
    convinced_line: str
    keywords: tuple[str, ...]
    persona: str = "kid"            # "kid" (built-in bank) or "classmate" (syllabus lessons)
    source: str = "bank"            # "bank" or "syllabus"
    context: str = ""               # e.g. "Semester III · CS301 Data Structures · Unit II"
    mock_wrong: tuple[str, ...] = ()  # offline judge only: phrases that restate the misconception

    @property
    def key_point_ids(self) -> list[str]:
        return [kp.id for kp in self.key_points]

    def key_point(self, kp_id: str) -> KeyPoint | None:
        return next((kp for kp in self.key_points if kp.id == kp_id), None)


@dataclass(frozen=True)
class Bank:
    student_name: str
    misconceptions: tuple[Misconception, ...]

    @property
    def subjects(self) -> list[str]:
        seen: list[str] = []
        for m in self.misconceptions:
            if m.subject not in seen:
                seen.append(m.subject)
        return seen

    def get(self, misconception_id: str) -> Misconception:
        for m in self.misconceptions:
            if m.id == misconception_id:
                return m
        raise KeyError(misconception_id)

    def by_subject(self, subject: str) -> list[Misconception]:
        return [m for m in self.misconceptions if m.subject == subject]

    def pick(self, subject: str | None = None, rng: random.Random | None = None,
             exclude: set[str] | None = None) -> Misconception:
        """Pick a random misconception, optionally restricted to a subject.

        `exclude` avoids repeating recently played misconceptions while others remain.
        """
        rng = rng or random.Random()
        pool = self.by_subject(subject) if subject else list(self.misconceptions)
        if not pool:
            raise KeyError(f"No misconceptions for subject {subject!r}")
        fresh = [m for m in pool if not exclude or m.id not in exclude]
        return rng.choice(fresh or pool)


def parse_misconception(raw: dict) -> Misconception:
    """Validate one misconception dict (bank entry or AI-generated lesson)."""
    return _parse_misconception(raw)


def _parse_misconception(raw: dict) -> Misconception:
    missing = [f for f in _REQUIRED_FIELDS if f not in raw]
    if missing:
        raise BankError(f"Misconception {raw.get('id', '?')!r} is missing fields: {missing}")
    kps = []
    for kp in raw["key_points"]:
        for f in ("id", "text", "probe", "mock_keywords"):
            if f not in kp:
                raise BankError(f"Key point in {raw['id']!r} is missing {f!r}")
        kps.append(KeyPoint(
            id=kp["id"], text=kp["text"], probe=kp["probe"],
            mock_keywords=tuple(k.lower() for k in kp["mock_keywords"]),
        ))
    if not 2 <= len(kps) <= 4:
        raise BankError(f"Misconception {raw['id']!r} must have 2-4 key points, has {len(kps)}")
    if len({kp.id for kp in kps}) != len(kps):
        raise BankError(f"Duplicate key point ids in {raw['id']!r}")
    return Misconception(
        id=raw["id"], subject=raw["subject"], concept=raw["concept"],
        teach_prompt=raw["teach_prompt"], misconception=raw["misconception"],
        belief_detail=raw["belief_detail"], correct_idea=raw["correct_idea"],
        key_points=tuple(kps), opening_line=raw["opening_line"],
        check_question=raw["check_question"], convinced_line=raw["convinced_line"],
        keywords=tuple(k.lower() for k in raw["keywords"]),
        persona=raw.get("persona", "kid"), source=raw.get("source", "bank"), context=raw.get("context", ""),
        mock_wrong=tuple(str(p).lower() for p in raw.get("mock_wrong", [])),
    )


def misconception_to_dict(m: Misconception) -> dict:
    d = {k: getattr(m, k) for k in (
        "id", "subject", "concept", "teach_prompt", "misconception", "belief_detail", "correct_idea",
        "opening_line", "check_question", "convinced_line", "persona", "source", "context")}
    d["keywords"] = list(m.keywords)
    if m.mock_wrong:
        d["mock_wrong"] = list(m.mock_wrong)
    d["key_points"] = [{"id": kp.id, "text": kp.text, "probe": kp.probe, "mock_keywords": list(kp.mock_keywords)}
                       for kp in m.key_points]
    return d


def load_bank(path: str | Path = DEFAULT_BANK_PATH) -> Bank:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    items = [_parse_misconception(m) for m in data.get("misconceptions", [])]
    ids = [m.id for m in items]
    if len(set(ids)) != len(ids):
        raise BankError("Duplicate misconception ids in bank")
    if not 8 <= len(items) <= 10:
        raise BankError(f"Bank must contain 8-10 misconceptions, found {len(items)}")
    if len({m.subject for m in items}) != 3:
        raise BankError("Bank must cover exactly 3 subjects")
    return Bank(student_name=data.get("student_name", "Milo"), misconceptions=tuple(items))
