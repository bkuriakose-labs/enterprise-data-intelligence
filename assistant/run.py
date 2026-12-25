"""Ask the evaluation questions: ``python -m assistant.run --mode governed --ids E001,E005``.

Each question is asked once per mode and recorded; recorded questions are skipped unless
--again is given. Every call uses part of the Claude plan's usage limits.
"""

from __future__ import annotations

import argparse
import json

from assistant.ask import MODES, ask, find_claude, path_for, save
from evaluation.questions import load
from evaluation.score import expected_answers, score
from ingestion.olist.load import DSN


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Ask the evaluation questions through Claude.")
    p.add_argument("--mode", choices=MODES, action="append", required=True)
    p.add_argument("--ids", required=True, help="comma-separated question ids, or 'all'")
    p.add_argument("--again", action="store_true", help="ask even if already recorded")
    p.add_argument("--dsn", default=DSN)
    args = p.parse_args(argv)

    questions = {q.id: q for q in load()}
    ids = list(questions) if args.ids == "all" else args.ids.split(",")
    expected = expected_answers()
    claude = None
    tokens = cost = 0.0
    for mode in args.mode:
        for qid in ids:
            q = questions[qid]
            path = path_for(mode, qid)
            if path.exists() and not args.again:
                record = json.loads(path.read_text(encoding="utf-8"))
                fresh = ""
            else:
                claude = claude or find_claude()
                record = ask(q, mode, args.dsn, claude)
                save(record)
                fresh = " (new)"
                for a in record["attempts"]:
                    u = a["usage"]
                    tokens += sum(
                        u.get(k, 0)
                        for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens",
                                  "cache_read_input_tokens")
                    )  # fmt: skip
                    cost += a["estimated_api_cost_usd"] or 0
            verdict = score(q, record, expected)
            print(
                f"{mode:<9} {qid} {q.kind:<20} expect {q.expect:<7} got {record['outcome']:<8}"
                f" {verdict:<16} {len(record['attempts'])} call(s){fresh}"
            )
    print(f"this run: {tokens:,.0f} tokens, about US${cost:.2f} at API prices (not charged)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
