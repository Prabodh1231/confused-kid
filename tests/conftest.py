import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from confused_kid.bank import load_bank  # noqa: E402
from confused_kid.core import JudgeResult  # noqa: E402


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


class RecordingStudent:
    def __init__(self, error=None):
        self.directives = []
        self.error = error

    def reply(self, m, transcript, directive):
        self.directives.append(directive)
        if self.error:
            raise self.error
        return f"student reply ({directive.mode})"


def verdict(resolved, confidence=0.9, missing=()):
    return JudgeResult(resolved=resolved, confidence=confidence, missing_points=list(missing),
                       consistent=not (resolved and missing))
