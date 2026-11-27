import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from confused_kid.bank import load_bank  # noqa: E402
from confused_kid.core import JudgeResult  # noqa: E402


@pytest.fixture(autouse=True)
def _no_local_dotenv(monkeypatch, tmp_path_factory):
    """Keep a developer's real .env (API keys) out of the tests."""
    import confused_kid.config as config

    monkeypatch.setattr(config, "DOTENV_PATH", tmp_path_factory.getbasetemp() / "no-such.env")


@pytest.fixture(scope="session")
def bank():
    return load_bank()


@pytest.fixture
def falling(bank):
    return bank.get("phys_heavier_falls_faster")


class ScriptedJudge:
    """Returns queued verdicts (or raises queued exceptions) and records every call."""

    def __init__(self, *items):
        self.items = list(items)
        self.calls = 0

    def evaluate(self, m, transcript):
        self.calls += 1
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def evaluate_answer(self, quiz, q, transcript):
        self.last_transcript = list(transcript)
        return self.evaluate(q, transcript)


class RecordingStudent:
    def __init__(self, error=None):
        self.directives = []
        self.error = error

    def reply(self, m, transcript, directive):
        self.directives.append(directive)
        if self.error:
            raise self.error
        return f"student reply ({directive.mode})"

    def quiz_reply(self, quiz, q, transcript, directive):
        return self.reply(q, transcript, directive)


def verdict(resolved, confidence=0.9, missing=()):
    return JudgeResult(resolved=resolved, confidence=confidence, missing_points=list(missing),
                       consistent=not (resolved and missing))


@pytest.fixture(scope="session")
def sample_text():
    return (ROOT / "data" / "sample_syllabus.txt").read_text(encoding="utf-8")


@pytest.fixture
def sample_syllabus(sample_text):
    from confused_kid.syllabus import parse_syllabus_text

    return parse_syllabus_text(sample_text, title="Sample", source="sample")


class FakeBackend:
    """Records calls and returns queued replies (strings) or raises queued exceptions."""

    provider = "fake"

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def complete(self, *, role, system, messages, json_schema=None):
        self.calls.append({"role": role, "system": system, "messages": messages, "schema": json_schema})
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
