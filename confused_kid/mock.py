"""Offline stand-ins for the two LLM roles, so the app and eval run with no API key.

* MockStudent replies with the bank's hand-written, in-character lines.
* MockJudge is a transparent keyword baseline: a key point counts as covered when one of
  its ``mock_keywords`` appears in the teacher's messages without being negated ("air resistance
  doesn't matter" does not count). A latest message that restates the misconception (one of the
  entry's ``mock_wrong`` phrases, not negated or attributed to someone else) is never resolved.
  It still can't tell right from wrong in general. The eval script reports how this baseline
  scores, which is a useful floor for the real LLM judge to beat.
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


# A keyword right after one of these words is negated ("it's not air resistance").
_NEGATORS = frozenset({"not", "no", "never", "isn't", "doesn't", "don't", "didn't", "aren't", "wasn't",
                       "won't", "can't", "cannot", "nor", "shouldn't", "wouldn't", "couldn't", "mustn't"})
# A wrong claim right after one of these is negated or reported, not asserted ("some people think ...").
_REPORTED = _NEGATORS | {"think", "thinks", "thought", "believe", "believes", "myth", "seems", "assume",
                         "assumes", "wrong", "false", "misconception"}
# A keyword followed by one of these is dismissed ("air resistance doesn't matter").
_DISMISSALS = ("does not matter", "doesn't matter", "do not matter", "don't matter", "is not the reason",
               "isn't the reason", "has nothing to do", "have nothing to do", "is irrelevant", "is not why",
               "isn't why", "doesn't explain", "does not explain")
_WORD = re.compile(r"[a-z0-9']+")
# Word endings allowed after a keyword, so "stack" matches "stacks" and "tilt" matches "tilted".
_INFLECTION = re.compile(r"(?:s|es|d|ed|ing)(?![a-z0-9])")


def _word_end(text: str, phrase: str, end: int) -> int | None:
    """Where the word containing a match of ``phrase`` ends, or None if the match runs into a longer word."""
    if not phrase[-1].isalnum() or end == len(text) or not text[end].isalnum():
        return end
    if phrase[-1].isalpha():
        m = _INFLECTION.match(text, end)
        if m:
            return m.end()
    return None


def asserted(text: str, phrase: str, blockers: frozenset[str] = _NEGATORS, window: int = 2) -> bool:
    """True if ``phrase`` occurs in ``text`` as whole words without being negated or dismissed.

    A match must start at a word boundary and end at one, or with a plain inflection ("stack" matches
    "stacks", but "12" doesn't match "120" and "used" doesn't match "confused"). ``text`` must already
    be normalised. An occurrence is negated when one of ``blockers`` is among the ``window`` words
    before it, and dismissed when a phrase like "doesn't matter" follows it.
    """
    if not phrase:
        return False
    start = text.find(phrase)
    while start != -1:
        left_ok = not phrase[0].isalnum() or start == 0 or not text[start - 1].isalnum()
        end = _word_end(text, phrase, start + len(phrase))
        if left_ok and end is not None:
            before = _WORD.findall(text[:start])[-window:]
            after = text[end:].lstrip(" ,")
            if not any(w in blockers for w in before) and not after.startswith(_DISMISSALS):
                return True
        start = text.find(phrase, start + 1)
    return False


def _mentions(texts: list[str], keywords) -> bool:
    """Some keyword is asserted (not negated or dismissed) in at least one of the normalised texts."""
    return any(asserted(t, k) for t in texts for k in keywords)


def restates_misconception(text: str, m: Misconception) -> bool:
    """The text asserts one of the misconception's tell-tale phrases (``mock_wrong``)."""
    return any(asserted(text, p, _REPORTED, 3) for p in m.mock_wrong)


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
            return JudgeResult(False, 0.9, m.key_point_ids, source="keyword")
        texts = [_norm(t.text) for t in teacher_turns]
        last = texts[-1]
        covered = {kp.id for kp in m.key_points if _mentions(texts, kp.mock_keywords)}
        missing = [kp.id for kp in m.key_points if kp.id not in covered]

        # If the student's latest substantive message was a "check" doubt (ignoring intermediate
        # clarify/redirect detours), a teacher message since that check must engage the topic.
        last_check_idx = None
        for idx in range(len(transcript) - 1, -1, -1):
            t = transcript[idx]
            if t.role == "student" and t.mode not in ("clarify", "redirect"):
                if t.mode == "check":
                    last_check_idx = idx
                break
        answered_check = True
        if last_check_idx is not None:
            since_check = [_norm(t.text) for t in transcript[last_check_idx + 1:] if t.role == "teacher"]
            answered_check = any(_mentions(since_check, kp.mock_keywords) for kp in m.key_points)

        # Restating the misconception (e.g. "the heavy one always wins") is never a resolution.
        wrong = restates_misconception(last, m)
        resolved = not missing and answered_check and not wrong
        confidence = 0.9 if resolved else (0.85 if wrong else 0.8)
        if len(last.split()) < 6:
            confidence = 0.45            # too short to judge: triggers a clarifying question
        if any(h in last for h in _HEDGES):
            confidence -= 0.25
        return JudgeResult(resolved, round(max(confidence, 0.05), 2), missing, source="keyword")

    def evaluate_answer(self, quiz, q, transcript: list[Turn]) -> JudgeResult:
        """Keyword baseline for quiz answers: a point is covered when one of its evidence phrases appears."""
        answers = [t for t in transcript if t.role == "teacher"]
        if not answers:
            return JudgeResult(False, 0.9, q.point_ids, source="keyword")
        texts = [_norm(t.text) for t in answers]
        all_text, last = " ".join(texts), texts[-1]
        covered = {p.id for p in q.points if _mentions(texts, p.mock_keywords)}
        missing = [p.id for p in q.points if p.id not in covered]
        resolved = not missing and len(all_text.split()) >= 6
        confidence = 0.85
        if len(last.split()) < 4:
            confidence = 0.45
        if any(h in last for h in _HEDGES):
            confidence -= 0.25
        return JudgeResult(resolved, round(max(confidence, 0.05), 2), missing, source="keyword")
