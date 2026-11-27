import json
from collections import Counter

import pytest

from confused_kid.bank import BankError, load_bank


def test_bank_shape(bank):
    assert 8 <= len(bank.misconceptions) <= 10
    assert sorted(bank.subjects) == ["Biology", "Math", "Physics"]
    counts = Counter(m.subject for m in bank.misconceptions)
    assert all(n >= 2 for n in counts.values())


def test_every_misconception_is_complete(bank):
    for m in bank.misconceptions:
        assert 2 <= len(m.key_points) <= 4
        assert m.opening_line and m.check_question and m.convinced_line
        assert m.keywords, m.id
        for kp in m.key_points:
            assert kp.probe.strip() and kp.mock_keywords, (m.id, kp.id)


def test_pick_respects_subject_and_exclude(bank):
    import random

    rng = random.Random(0)
    for _ in range(20):
        assert bank.pick("Math", rng).subject == "Math"
    math_ids = {m.id for m in bank.by_subject("Math")}
    keep = next(iter(math_ids))
    assert bank.pick("Math", rng, exclude=math_ids - {keep}).id == keep
    # Excluding everything falls back to the full pool instead of failing.
    assert bank.pick("Math", rng, exclude=math_ids).subject == "Math"


def test_too_small_bank_is_rejected(tmp_path):
    from confused_kid.bank import DEFAULT_BANK_PATH

    data = json.loads(DEFAULT_BANK_PATH.read_text())
    data["misconceptions"] = data["misconceptions"][:5]
    p = tmp_path / "bank.json"
    p.write_text(json.dumps(data))
    with pytest.raises(BankError, match="8-10"):
        load_bank(p)


def test_missing_field_is_rejected(tmp_path):
    from confused_kid.bank import DEFAULT_BANK_PATH

    data = json.loads(DEFAULT_BANK_PATH.read_text())
    del data["misconceptions"][0]["correct_idea"]
    p = tmp_path / "bank.json"
    p.write_text(json.dumps(data))
    with pytest.raises(BankError, match="correct_idea"):
        load_bank(p)
