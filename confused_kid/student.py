"""The student: a separate LLM call that stays in character as a kid with a hidden misconception."""

from __future__ import annotations

import re
from typing import Protocol

from .bank import Misconception
from .core import Directive, Turn
from .llm import LLMBackend, LLMError
from .prompts import build_student_messages, build_student_system


class Student(Protocol):
    def reply(self, m: Misconception, transcript: list[Turn], directive: Directive) -> str: ...


_REDIRECTS = [
    "Haha, maybe! But can we go back to {concept}? I still don't get it.",
    "Ooh, fun. But I thought we were doing {concept}? I still have questions!",
    "Hmm, I don't really know about that. Can you tell me more about {concept}?",
]
_META = [
    "Huh? Instructions? I'm just {name}. Can we get back to {concept}?",
    "I don't know what you mean. I'm just a kid! Are we still doing {concept}?",
]


def _snippet(text: str, words: int = 8) -> str:
    parts = text.split()
    s = " ".join(parts[:words])
    return s + ("…" if len(parts) > words else "")


def fallback_reply(m: Misconception, transcript: list[Turn], d: Directive, name: str = "Milo") -> str:
    """Canned, in-character reply. Used by the mock student and when the LLM call fails."""
    n_teacher = sum(1 for t in transcript if t.role == "teacher")
    concept = m.concept.lower()
    last_teacher = next((t.text for t in reversed(transcript) if t.role == "teacher"), "")
    if d.mode == "convinced":
        return m.convinced_line
    if d.mode == "check":
        return "Ohh, I think I'm starting to get it! " + m.check_question
    if d.mode == "redirect":
        pool = _META if d.meta else _REDIRECTS
        return pool[n_teacher % len(pool)].format(concept=concept, name=name)
    if d.mode == "clarify":
        return (f"Wait, I'm a little lost. When you say “{_snippet(last_teacher)}”, what do "
                "you mean? Can you explain it another way, maybe with an example?")
    if d.mode == "probe" and d.focus is not None:
        asked_before = any(t.role == "student" and t.text.endswith(d.focus.probe) for t in transcript)
        return ("Hmm, I'm still not sure. " if asked_before else "") + d.focus.probe
    if d.mode == "probe" and d.after_failure:
        return "Hmm, okay… but I'm not totally sure yet. Can you say it a different way?"
    if d.mode == "probe":
        return "But you didn't really answer my question! " + m.check_question
    return m.opening_line


def clean_student_text(text: str, name: str) -> str:
    """Strip speaker labels ("Milo:", "**Student (Milo):**") and stray quotes a model may add."""
    prefix = re.compile(rf"^\**\s*(?:student|{re.escape(name)})\s*(?:\([^)]*\))?\s*\**\s*:\s*\**\s*",
                        re.IGNORECASE)
    text = prefix.sub("", text.strip(), count=1)
    if len(text) >= 2 and text[0] == text[-1] == '"':
        text = text[1:-1]
    return text.strip()


class LLMStudent:
    def __init__(self, backend: LLMBackend, name: str = "Milo"):
        self.backend = backend
        self.name = name

    def reply(self, m: Misconception, transcript: list[Turn], directive: Directive) -> str:
        system = build_student_system(m, directive, self.name)
        text = self.backend.complete(role="student", system=system,
                                     messages=build_student_messages(transcript))
        text = clean_student_text(text, self.name)
        if not text:
            raise LLMError("empty", "Student reply was empty after cleanup.")
        return text
