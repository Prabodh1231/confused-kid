"""The judge: a separate LLM call that returns {resolved, confidence, missing_points}."""

from __future__ import annotations

import json
import re
from typing import Protocol

from .bank import Misconception
from .core import JudgeResult, Turn
from .llm import LLMBackend, Message
from .personas import persona_for
from .prompts import (
    JUDGE_REPAIR_MESSAGE,
    JUDGE_SCHEMA,
    JUDGE_SYSTEM,
    QUIZ_JUDGE_SYSTEM,
    build_judge_user_message,
    build_quiz_judge_message,
)


class JudgeParseError(ValueError):
    """The judge's reply could not be turned into a valid verdict."""


class Judge(Protocol):
    def evaluate(self, m: Misconception, transcript: list[Turn]) -> JudgeResult: ...


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def _extract_json_object(text: str) -> dict:
    cleaned = _FENCE.sub("", text.strip())
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass
    # Fall back to the first balanced {...} block (models sometimes add prose around it).
    start = cleaned.find("{")
    while start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(cleaned)):
            ch = cleaned[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            elif ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        obj = json.loads(cleaned[start:i + 1])
                        if isinstance(obj, dict):
                            return obj
                    except json.JSONDecodeError:
                        pass
                    break
        start = cleaned.find("{", start + 1)
    raise JudgeParseError(f"No JSON object found in judge reply: {text[:200]!r}")


def _to_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("true", "yes", "1"):
        return True
    if isinstance(value, str) and value.strip().lower() in ("false", "no", "0"):
        return False
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    raise JudgeParseError(f"'resolved' must be a boolean, got {value!r}")


def _to_confidence(value, notes: list[str]) -> float:
    try:
        conf = float(str(value).strip().rstrip("%"))
    except (TypeError, ValueError) as e:
        raise JudgeParseError(f"'confidence' must be a number, got {value!r}") from e
    if 1 < conf <= 100:
        notes.append("confidence given as a percentage; rescaled")
        conf /= 100
    if not 0 <= conf <= 1:
        notes.append("confidence out of range; clamped")
        conf = min(max(conf, 0.0), 1.0)
    return round(conf, 3)


def _normalize_points(value, valid_ids: list[str], notes: list[str]) -> list[str]:
    if value is None:
        value = []
    if isinstance(value, str):
        value = [value] if value.strip() else []
    if not isinstance(value, list):
        raise JudgeParseError(f"'missing_points' must be a list, got {value!r}")
    lookup = {v.lower(): v for v in valid_ids}
    out: list[str] = []
    for item in value:
        key = str(item).strip().strip("`'\"")
        key = key.split(":")[0].strip().strip("`'\"").lower()   # tolerate "`same_acceleration`: All objects ..."
        match = lookup.get(key)
        if match is None:
            notes.append(f"ignored unknown key point id {item!r}")
        elif match not in out:
            out.append(match)
    return sorted(out, key=valid_ids.index)


def parse_judge_output(text: str, valid_ids: list[str]) -> JudgeResult:
    """Parse and validate a judge reply. Tolerates code fences, prose and loose types."""
    obj = _extract_json_object(text)
    for key in ("resolved", "confidence", "missing_points"):
        if key not in obj:
            raise JudgeParseError(f"Judge reply is missing {key!r}: {obj!r}")
    notes: list[str] = []
    said_resolved = _to_bool(obj["resolved"])
    missing = _normalize_points(obj["missing_points"], valid_ids, notes)
    # The list of missing points is the source of truth: resolved means nothing is missing.
    # If the model's own `resolved` disagrees, the verdict is inconsistent and the engine asks
    # for clarification instead of counting it as confirmed or not resolved.
    resolved = not missing
    consistent = said_resolved == resolved
    if not consistent:
        notes.append(f"resolved={str(said_resolved).lower()} contradicts missing_points={missing}")
    return JudgeResult(
        resolved=resolved,
        confidence=_to_confidence(obj["confidence"], notes),
        missing_points=missing,
        consistent=consistent,
        notes=notes,
    )


class LLMJudge:
    """Judge backed by an LLM. Retries once with a repair prompt if the JSON is invalid."""

    def __init__(self, backend: LLMBackend, student_name: str = "Milo"):
        self.backend = backend
        self.student_name = student_name

    def evaluate(self, m: Misconception, transcript: list[Turn]) -> JudgeResult:
        user = build_judge_user_message(m, transcript, persona_for(m.persona).name)
        return self._verdict(JUDGE_SYSTEM, user, m.key_point_ids)

    def evaluate_answer(self, quiz, q, transcript: list[Turn]) -> JudgeResult:
        """Quiz mode: grade the user's answer(s) to one question against its expected points."""
        user = build_quiz_judge_message(quiz, q, transcript, persona_for(quiz.persona).name)
        return self._verdict(QUIZ_JUDGE_SYSTEM, user, q.point_ids)

    def _verdict(self, system: str, user: str, valid_ids: list[str]) -> JudgeResult:
        messages = [Message("user", user)]
        text = self.backend.complete(role="judge", system=system, messages=messages, json_schema=JUDGE_SCHEMA)
        try:
            return parse_judge_output(text, valid_ids)
        except JudgeParseError:
            messages += [Message("assistant", text), Message("user", JUDGE_REPAIR_MESSAGE)]
            text = self.backend.complete(role="judge", system=system, messages=messages, json_schema=JUDGE_SCHEMA)
            result = parse_judge_output(text, valid_ids)
            result.notes.append("needed a JSON repair retry")
            return result
