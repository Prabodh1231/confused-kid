"""Score the judge on 30 labeled teacher explanations.

Usage:
    python evals/run_judge_eval.py                       # provider from LLM_PROVIDER / keys (mock if none)
    python evals/run_judge_eval.py --provider mock       # offline keyword baseline
    python evals/run_judge_eval.py --provider openrouter --model nvidia/nemotron-3-ultra-550b-a55b:free --sleep 4
    python evals/run_judge_eval.py --provider anthropic  # claude-opus-5-5 by default

Each sample is judged as a one-turn transcript: the student's opening line, then the
teacher explanation. The report covers:

* resolved: accuracy, precision, recall, F1, and the false-confirm rate (the costly error,
  because it would raise the meter when it shouldn't)
* missing_points: micro precision, recall and F1 over (sample, key point) pairs, plus exact-set match
* calibration: Brier score, ECE, and mean confidence when right vs. wrong
* the app's low-confidence fallback: how often the judge abstains (confidence < threshold)
  and its accuracy on the samples it doesn't abstain on
* breakdowns by category and subject, plus JSON validity and latency
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from confused_kid.bank import Bank, load_bank  # noqa: E402
from confused_kid.config import build_components, load_settings  # noqa: E402
from confused_kid.core import Turn  # noqa: E402
from confused_kid.judge import JudgeParseError  # noqa: E402
from confused_kid.llm import LLMError  # noqa: E402

DEFAULT_SAMPLES = ROOT / "evals" / "judge_samples.json"


def load_samples(path: Path, bank: Bank) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    samples = data["samples"]
    for s in samples:
        m = bank.get(s["misconception_id"])          # KeyError if the id is unknown
        unknown = set(s["expected"]["missing_points"]) - set(m.key_point_ids)
        if unknown:
            raise ValueError(f"{s['id']}: unknown key point ids {unknown}")
        if s["expected"]["resolved"] and s["expected"]["missing_points"]:
            raise ValueError(f"{s['id']}: resolved samples must have no missing points")
    return samples


def _safe_div(a: float, b: float) -> float:
    return a / b if b else 0.0


def _prf(tp: int, fp: int, fn: int) -> dict:
    p, r = _safe_div(tp, tp + fp), _safe_div(tp, tp + fn)
    return {"precision": round(p, 3), "recall": round(r, 3),
            "f1": round(_safe_div(2 * p * r, p + r), 3)}


def compute_metrics(rows: list[dict], threshold: float) -> dict:
    ok = [r for r in rows if r["error"] is None]
    tp = sum(1 for r in ok if r["pred_resolved"] and r["exp_resolved"])
    fp = sum(1 for r in ok if r["pred_resolved"] and not r["exp_resolved"])
    tn = sum(1 for r in ok if not r["pred_resolved"] and not r["exp_resolved"])
    fn = sum(1 for r in ok if not r["pred_resolved"] and r["exp_resolved"])
    negatives = sum(1 for r in rows if not r["exp_resolved"])

    # missing_points as multi-label classification over (sample, key point) pairs
    mp_tp = mp_fp = mp_fn = exact = 0
    for r in ok:
        pred, exp = set(r["pred_missing"]), set(r["exp_missing"])
        mp_tp += len(pred & exp)
        mp_fp += len(pred - exp)
        mp_fn += len(exp - pred)
        exact += pred == exp

    # calibration: p(resolved) = confidence if the judge said resolved, else 1 - confidence
    brier, bins = 0.0, defaultdict(list)
    conf_right, conf_wrong = [], []
    for r in ok:
        p_res = r["confidence"] if r["pred_resolved"] else 1 - r["confidence"]
        brier += (p_res - float(r["exp_resolved"])) ** 2
        bins[min(int(r["confidence"] * 5), 4)].append((r["confidence"], r["correct"]))
        (conf_right if r["correct"] else conf_wrong).append(r["confidence"])
    ece = (sum(len(v) / len(ok) * abs(sum(c for _, c in v) / len(v) - sum(p for p, _ in v) / len(v))
               for v in bins.values()) if ok else 0.0)

    confident = [r for r in ok if r["confidence"] >= threshold]
    return {
        "n": len(rows),
        "errors": len(rows) - len(ok),
        "json_valid_rate": round(_safe_div(len(ok), len(rows)), 3),
        "resolved": {
            # API errors count as wrong so failures can't inflate the score
            "accuracy": round(_safe_div(tp + tn, len(rows)), 3),
            **_prf(tp, fp, fn),
            "confusion": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
            "false_confirm_rate": round(_safe_div(fp, negatives), 3),
        },
        "missing_points": {**_prf(mp_tp, mp_fp, mp_fn),
                           "exact_set_match": round(_safe_div(exact, len(rows)), 3)},
        "calibration": {
            "brier": round(_safe_div(brier, len(ok)), 3),
            "ece": round(ece, 3),
            "mean_conf_when_right": round(_safe_div(sum(conf_right), len(conf_right)), 3),
            "mean_conf_when_wrong": round(_safe_div(sum(conf_wrong), len(conf_wrong)), 3),
        },
        "selective": {
            "threshold": threshold,
            "abstain_rate": round(1 - _safe_div(len(confident), len(rows)), 3),
            "accuracy_when_confident": round(_safe_div(sum(r["correct"] for r in confident), len(confident)), 3),
            "false_confirms_when_confident": sum(1 for r in confident if r["pred_resolved"] and not r["exp_resolved"]),
        },
        "latency_s_mean": round(_safe_div(sum(r["latency_s"] for r in rows), len(rows)), 3),
    }


def breakdown(rows: list[dict], key: str) -> dict:
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups[r[key]].append(r)
    return {k: {"n": len(v), "accuracy": round(sum(r["correct"] for r in v) / len(v), 3)}
            for k, v in sorted(groups.items())}


def run(provider: str | None, model: str | None, samples_path: Path, threshold: float,
        limit: int | None, sleep: float, verbose: bool) -> dict:
    bank = load_bank()
    samples = load_samples(samples_path, bank)[:limit]
    settings = load_settings(provider=provider)
    if model:
        settings.judge_model = settings.student_model = model
    _, judge = build_components(settings, bank.student_name)
    print(f"Judge: {settings.label}  |  samples: {len(samples)}  |  threshold: {threshold}\n")

    rows = []
    for i, s in enumerate(samples):
        m = bank.get(s["misconception_id"])
        transcript = [Turn("student", m.opening_line, mode="open"), Turn("teacher", s["explanation"])]
        t0 = time.perf_counter()
        error, verdict = None, None
        try:
            verdict = judge.evaluate(m, transcript)
        except (LLMError, JudgeParseError) as e:
            error = f"{type(e).__name__}: {e}"
        latency = time.perf_counter() - t0
        exp = s["expected"]
        row = {
            "id": s["id"], "misconception_id": m.id, "subject": m.subject, "category": s["category"],
            "exp_resolved": exp["resolved"], "exp_missing": exp["missing_points"],
            "pred_resolved": verdict.resolved if verdict else None,
            "pred_missing": verdict.missing_points if verdict else None,
            "confidence": verdict.confidence if verdict else None,
            "notes": verdict.notes if verdict else [],
            "correct": bool(verdict and verdict.resolved == exp["resolved"]),
            "error": error, "latency_s": round(latency, 3),
        }
        rows.append(row)
        mark = "ERR " if error else ("ok  " if row["correct"] else "MISS")
        detail = error or (f"resolved={verdict.resolved!s:5} conf={verdict.confidence:.2f} "
                           f"missing={verdict.missing_points}")
        if verbose or not row["correct"]:
            print(f"  [{mark}] {s['id']} {s['category']:16} expected={exp['resolved']!s:5} {detail}")
        if sleep and i < len(samples) - 1:
            time.sleep(sleep)

    return {
        "judge": settings.label, "provider": settings.provider, "model": settings.judge_model,
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "metrics": compute_metrics(rows, threshold),
        "by_category": breakdown(rows, "category"),
        "by_subject": breakdown(rows, "subject"),
        "rows": rows,
    }


def print_report(report: dict) -> None:
    mt = report["metrics"]
    r, mp, cal, sel = mt["resolved"], mt["missing_points"], mt["calibration"], mt["selective"]
    c = r["confusion"]
    print("\n" + "=" * 64)
    print(f"Judge eval: {report['judge']}")
    print("=" * 64)
    print(f"resolved  accuracy {r['accuracy']:.1%}   precision {r['precision']:.2f}   "
          f"recall {r['recall']:.2f}   F1 {r['f1']:.2f}")
    print(f"          confusion TP {c['tp']}  FP {c['fp']}  TN {c['tn']}  FN {c['fn']}   "
          f"false-confirm rate {r['false_confirm_rate']:.1%}")
    print(f"missing   precision {mp['precision']:.2f}   recall {mp['recall']:.2f}   "
          f"F1 {mp['f1']:.2f}   exact-set {mp['exact_set_match']:.1%}")
    print(f"calibr.   Brier {cal['brier']:.3f}   ECE {cal['ece']:.3f}   conf right {cal['mean_conf_when_right']:.2f}"
          f" / wrong {cal['mean_conf_when_wrong']:.2f}")
    print(f"fallback  abstains (conf < {sel['threshold']}) {sel['abstain_rate']:.1%}   "
          f"accuracy when confident {sel['accuracy_when_confident']:.1%}   "
          f"confident false-confirms {sel['false_confirms_when_confident']}")
    print(f"health    JSON valid {mt['json_valid_rate']:.1%}   errors {mt['errors']}   "
          f"mean latency {mt['latency_s_mean']:.2f}s")
    print("\nby category: " + "  ".join(f"{k} {v['accuracy']:.0%} (n={v['n']})"
                                        for k, v in report["by_category"].items()))
    print("by subject:  " + "  ".join(f"{k} {v['accuracy']:.0%} (n={v['n']})"
                                       for k, v in report["by_subject"].items()))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--provider", choices=["auto", "mock", "openrouter", "anthropic"], default=None)
    ap.add_argument("--model", help="judge model id (overrides the provider default)")
    ap.add_argument("--samples", type=Path, default=DEFAULT_SAMPLES)
    ap.add_argument("--threshold", type=float, default=0.6, help="low-confidence threshold used by the app")
    ap.add_argument("--limit", type=int, help="only run the first N samples")
    ap.add_argument("--sleep", type=float, default=0.0, help="seconds between calls (free-tier rate limits)")
    ap.add_argument("--out", type=Path, help="write the JSON report here (default: evals/results/<provider>-<time>.json)")
    ap.add_argument("--min-accuracy", type=float, help="exit 1 if resolved accuracy is below this (for CI)")
    ap.add_argument("-v", "--verbose", action="store_true", help="print every sample, not just misses")
    args = ap.parse_args(argv)

    try:
        report = run(args.provider, args.model, args.samples, args.threshold, args.limit, args.sleep, args.verbose)
    except ValueError as e:     # e.g. missing API key
        print(f"error: {e}", file=sys.stderr)
        return 2
    print_report(report)

    out = args.out or ROOT / "evals" / "results" / (
        f"{report['provider']}-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nReport written to {out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}")

    if args.min_accuracy is not None and report["metrics"]["resolved"]["accuracy"] < args.min_accuracy:
        print(f"FAIL: accuracy below {args.min_accuracy}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
