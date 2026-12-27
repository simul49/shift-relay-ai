"""Compare a note-only baseline against the actual sensor reconciliation workflow."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from shiftrelay.analysis import analyze
from shiftrelay.config import Settings
from shiftrelay.intake import interpret
from shiftrelay.schemas import NoteText

DATA = Path(__file__).resolve().parents[1] / "eval" / "scenarios.csv"
MINUTE = 60_000


def run_case(row, settings):
    note = NoteText(text=row["note"], language=row["language"])
    state, method = interpret(note, settings)
    now = 120 * MINUTE
    events = [{"id": 1, "kind": "note", "line": 1, "state": state, "at": now - 10 * MINUTE}]
    if row["reading"]:
        events.append(
            {
                "id": 2,
                "kind": "signal",
                "line": 1,
                "state": row["reading"],
                "at": now - int(row["reading_age_min"]) * MINUTE,
            }
        )
    found = analyze(1, events, now, 60)["lines"][0]["code"]
    return {
        **row,
        "claim": state,
        "method": method,
        "issue": found,
        "needs_review": row["expected_issue"] != "clear",
        "notes_only": state != "running",
        "combined": found != "clear",
    }


def metrics(rows, key):
    pairs = Counter((row["needs_review"], row[key]) for row in rows)
    tp, fp, tn, fn = (
        pairs[idx] for idx in ((True, True), (False, True), (False, False), (True, False))
    )
    return {
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "precision": round(tp / (tp + fp or 1), 3),
        "recall": round(tp / (tp + fn or 1), 3),
        "f1": round(2 * tp / (2 * tp + fp + fn or 1), 3),
    }


def evaluate(path=DATA):
    settings = Settings(_env_file=None, ollama_model=None)
    with path.open(encoding="utf-8-sig", newline="") as data:
        rows = [run_case(row, settings) for row in csv.DictReader(data)]
    summary = {
        "scenarios": len(rows),
        "correct_claims": sum(row["claim"] == row["expected_claim"] for row in rows),
        "correct_issue_codes": sum(row["issue"] == row["expected_issue"] for row in rows),
        "notes_only": metrics(rows, "notes_only"),
        "combined": metrics(rows, "combined"),
        "by_language": {
            lang: metrics([r for r in rows if r["language"] == lang], "combined")
            for lang in ("en", "bn", "zh")
        },
        "review_ids": [
            r["id"]
            for r in rows
            if r["claim"] != r["expected_claim"] or r["issue"] != r["expected_issue"]
        ],
    }
    return summary, rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=DATA)
    parser.add_argument("--output", type=Path, help="Optionally save per-case predictions as JSON.")
    args = parser.parse_args()
    result, cases = evaluate(args.cases)
    print(json.dumps(result, indent=2))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps({"summary": result, "cases": cases}, ensure_ascii=False, indent=2) + "\n"
        )
