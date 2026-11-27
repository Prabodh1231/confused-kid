"""Offline stand-ins for the two LLM roles, so the app and eval run with no API key.

* MockStudent replies with the bank's hand-written, in-character lines.
* MockJudge is a transparent keyword baseline: a key point counts as covered when one of
  its ``mock_keywords`` appears in the teacher's messages. The eval script reports how this
  baseline scores, which is a useful floor for the real LLM judge to beat.
"""

from __future__ import annotations

import re
import time

from .bank import Misconception
from .core import Directive, JudgeResult, Turn
from .personas import persona_for
from .student import fallback_quiz_reply, fallback_reply

_HEDGES = ("i think", "maybe", "not sure", "probably", "kind of", "sort of", "i guess", "idk",
           "i don't know", "perhaps")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().replace("’", "'"))


class MockStudent:
    def __init__(self, name: str = "Milo", delay: float = 0.0):
        self.name = name
        self.delay = delay      # optional pause so the UI's typing indicator is visible offline

    def reply(self, m: Misconception, transcript: list[Turn], directive: Directive) -> str:
        if self.delay > 0:
            time.sleep(self.delay)
        return fallback_reply(m, transcript, directive, self.name)

    def quiz_reply(self, quiz, q, transcript: list[Turn], directive: Directive) -> str:
        if self.delay > 0:
            time.sleep(self.delay)
        return fallback_quiz_reply(quiz, q, transcript, directive, persona_for(quiz.persona).name)


class MockJudge:
    def evaluate(self, m: Misconception, transcript: list[Turn]) -> JudgeResult:
        teacher_turns = [t for t in transcript if t.role == "teacher"]
        if not teacher_turns:
            return JudgeResult(False, 0.9, m.key_point_ids)
        all_text = _norm(" ".join(t.text for t in teacher_turns))
        last = _norm(teacher_turns[-1].text)
        covered = {kp.id for kp in m.key_points if any(k in all_text for k in kp.mock_keywords)}
        missing = [kp.id for kp in m.key_points if kp.id not in covered]

        # If the student's latest message was a "check" doubt, the latest answer must engage it.
        last_student = next((t for t in reversed(transcript[:-1]) if t.role == "student"), None)
        answered_check = True
        if last_student is not None and last_student.mode == "check":
            answered_check = any(k in last for kp in m.key_points for k in kp.mock_keywords)

        resolved = not missing and answered_check
        confidence = 0.9 if resolved else 0.8
        if len(last.split()) < 6:
            confidence = 0.45            # too short to judge: triggers a clarifying question
        if any(h in last for h in _HEDGES):
            confidence -= 0.25
        return JudgeResult(resolved, round(max(confidence, 0.05), 2), missing)

    def evaluate_answer(self, quiz, q, transcript: list[Turn]) -> JudgeResult:
        """Keyword baseline for quiz answers: a point is covered when one of its evidence phrases appears."""
        answers = [t for t in transcript if t.role == "teacher"]
        if not answers:
            return JudgeResult(False, 0.9, q.point_ids)
        all_text = _norm(" ".join(t.text for t in answers))
        last = _norm(answers[-1].text)
        covered = {p.id for p in q.points if any(k in all_text for k in p.mock_keywords)}
        missing = [p.id for p in q.points if p.id not in covered]
        resolved = not missing and len(all_text.split()) >= 6
        confidence = 0.85
        if len(last.split()) < 4:
            confidence = 0.45
        if any(h in last for h in _HEDGES):
            confidence -= 0.25
        return JudgeResult(resolved, round(max(confidence, 0.05), 2), missing)
