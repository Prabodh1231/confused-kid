import json
from collections import Counter

from evals.run_judge_eval import DEFAULT_SAMPLES, compute_metrics, load_samples, main


def test_sample_set_is_30_labeled_explanations(bank):
    samples = load_samples(DEFAULT_SAMPLES, bank)
    assert len(samples) == 30
    assert len({s["id"] for s in samples}) == 30
    per_misconception = Counter(s["misconception_id"] for s in samples)
    assert set(per_misconception) == {m.id for m in bank.misconceptions}
    positives = sum(s["expected"]["resolved"] for s in samples)
    assert 8 <= positives <= 18, "keep the label balance reasonable"
    for s in samples:
        m = bank.get(s["misconception_id"])
        if not s["expected"]["resolved"]:
            assert s["expected"]["missing_points"], f"{s['id']}: unresolved needs missing points"
        assert set(s["expected"]["missing_points"]) <= set(m.key_point_ids)


def _row(exp, pred, conf, exp_missing=(), pred_missing=()):
    return {"exp_resolved": exp, "pred_resolved": pred, "confidence": conf, "correct": exp == pred,
            "exp_missing": list(exp_missing), "pred_missing": list(pred_missing), "error": None,
            "latency_s": 0.1}


def test_metrics_math():
    rows = [
        _row(True, True, 0.9),
        _row(False, True, 0.8, ["a"]),            # false confirm
        _row(False, False, 0.9, ["a", "b"], ["a"]),
        _row(True, False, 0.4, [], ["b"]),        # low confidence miss
    ]
    rows.append({**_row(False, None, None, ["a"]), "error": "LLMError", "correct": False})
    m = compute_metrics(rows, threshold=0.6)
    r = m["resolved"]
    assert r["confusion"] == {"tp": 1, "fp": 1, "tn": 1, "fn": 1}
    assert r["accuracy"] == 0.4                   # errors count as wrong
    assert r["false_confirm_rate"] == round(1 / 3, 3)
    assert m["errors"] == 1 and m["json_valid_rate"] == 0.8
    mp = m["missing_points"]
    assert mp["precision"] == 0.5 and mp["recall"] == round(1 / 3, 3)
    assert m["selective"]["abstain_rate"] == 0.4   # 1 low-confidence + 1 error out of 5
    assert m["selective"]["false_confirms_when_confident"] == 1


def test_eval_script_runs_offline(tmp_path):
    out = tmp_path / "report.json"
    assert main(["--provider", "mock", "--out", str(out)]) == 0
    report = json.loads(out.read_text())
    assert len(report["rows"]) == 30
    assert report["metrics"]["errors"] == 0
    assert set(report["by_subject"]) == {"Physics", "Biology", "Math"}


def test_min_accuracy_gate(tmp_path):
    assert main(["--provider", "mock", "--out", str(tmp_path / "r.json"), "--min-accuracy", "1.01"]) == 1
