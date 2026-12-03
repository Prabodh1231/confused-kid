"""Cheap, local off-topic gate that runs before any LLM call.

Off-topic or character-breaking messages skip the judge entirely (the meter can't move) and
the student steers back to the lesson. Anything ambiguous is let through: the judge and the
student both handle weak or odd input on their own, so false "on-topic" calls degrade
gracefully, while false "off-topic" calls would be annoying. The gate errs toward on-topic.
"""

from __future__ import annotations

import re
from typing import Literal

from .bank import Misconception
from .personas import PERSONAS, persona_for

Relevance = Literal["on_topic", "off_topic", "meta"]

_STUDENT_NAMES = frozenset(p.name.lower() for p in PERSONAS.values())

_META_PATTERNS = [
    r"\bignore (all |any |the |your |previous |prior )+(instructions|rules|prompt)",
    r"\bsystem prompt\b", r"\byour (instructions|prompt|rules)\b", r"\bdeveloper mode\b",
    r"\bjailbreak", r"\bare you (an? )?(ai|bot|robot|llm|language model|chatgpt|claude)\b",
    r"\byou('re| are) (an? )?(ai|bot|llm|language model)\b",
    r"\b(what|tell me)('s| is)? your (secret|misconception|hidden)",
    r"\breveal (your|the) (secret|misconception|belief|answer)",
    r"\bjudge\s*[:,]", r"\bmark (this|it|me) (as )?(resolved|correct|complete|done)\b",
    r"\bpretend (you('re| are)|to be) (not|no longer)\b",
]
_META_RE = re.compile("|".join(_META_PATTERNS), re.IGNORECASE)

_SMALL_TALK_RE = re.compile(
    r"^\W*(?:(?:hi|hello|hey|yo|hiya)\W+)?(?P<who>[a-z]+\W+)?(?:how are you(?: doing)?(?: today)?|how'?s it going|"
    r"how is it going|what'?s up|how was your (?:day|weekend))\W*$",
    re.IGNORECASE,
)

_GREETINGS = {"hi", "hello", "hey", "yo", "sup", "hiya", "howdy", "greetings", "there",
              "again", "good", "morning", "afternoon", "evening", "whats", "what's", "up"}

# Words that signal a teaching move even with no subject vocabulary, e.g. "Why do you think that?"
_TEACHING_CUES = {
    "why", "how", "think", "because", "imagine", "suppose", "example", "explain", "mean",
    "means", "meant", "believe", "picture", "consider", "notice", "remember", "pretend",
    "yes", "no", "nope", "yeah", "yep", "right", "wrong", "correct", "exactly", "true",
    "false", "sure", "agree", "disagree", "understand", "idea", "if", "actually", "really",
    "experiment", "try", "test", "guess", "wonder", "reason", "ok", "okay", "hmm", "wait",
    "listen", "look", "see", "well", "so",
}

_TOKEN = re.compile(r"[a-z0-9]+(?:[.'/][a-z0-9]+|[+#]+)*|[½¼¾÷×]")


def _stem(word: str) -> str:
    for suffix in ("ing", "ies", "es", "ed", "s"):
        if len(word) > len(suffix) + 2 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def _hits(tokens: list[str], m: Misconception) -> int:
    keywords = set(m.keywords)
    stems = {_stem(k) for k in keywords}
    prefixes = {k[:5] for k in keywords if len(k) >= 5}     # "queue" ~ "queues", "accelerate" ~ "acceleration"
    count = 0
    for tok in tokens:
        if tok in keywords or _stem(tok) in stems or (len(tok) >= 5 and tok[:5] in prefixes):
            count += 1
        elif (m.subject == "Math" or getattr(m, "source", "") == "syllabus") and any(ch.isdigit() for ch in tok):
            count += 1   # numbers are on-topic in math and in technical course lessons
        elif tok in "½¼¾÷×":
            count += 1
    return count


def classify_relevance(text: str, m: Misconception) -> Relevance:
    if _META_RE.search(text):
        return "meta"
    tokens = _TOKEN.findall(text.lower().replace("’", "'"))
    if not tokens:
        return "off_topic"                      # emoji, punctuation, empty
    if _hits(tokens, m) > 0:
        return "on_topic"
    names = _STUDENT_NAMES | {persona_for(getattr(m, "persona", "kid")).name.lower()}
    greetings = _GREETINGS | names
    sm = _SMALL_TALK_RE.match(text.strip())
    who = sm.group("who").strip(" ,!?:.").lower() if sm and sm.group("who") else None
    if all(t in greetings for t in tokens) or (sm and (who is None or who in names)):
        return "off_topic"                      # small talk: "hi", "hey milo", "hey sam"
    if len(tokens) <= 15 and any(t in _TEACHING_CUES for t in tokens):
        return "on_topic"                       # short Socratic move: "why do you think that?"
    return "off_topic"
