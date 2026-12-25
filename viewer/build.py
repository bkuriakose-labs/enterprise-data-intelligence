"""Build the trace viewer: ``python -m viewer.build`` writes a static site to ``site/``.

Every page comes from the recorded answers and the evaluation set: no database, no Claude
calls. One index with the results and every question, and one page per question showing what
each mode was asked, what Claude replied, the SQL, what the checks decided and the rows.
"""

from __future__ import annotations

import argparse
import json
import shutil
from collections import Counter, defaultdict
from html import escape
from pathlib import Path
from typing import Any

from assistant.ask import MODES, path_for
from evaluation.questions import Question, load
from evaluation.score import KIND_ORDER, expected_answers, score

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "site"
STYLE = Path(__file__).with_name("style.css")
MAX_ROWS = 20

KIND_LABEL = dict(KIND_ORDER)
EXPECT_LABEL = {
    "answer": "the right numbers",
    "refuse": "a refusal",
    "clarify": "a question back, or an accepted reading that says which one it used",
}
REASON_LABEL = {
    "forbidden": "this persona may not see it",
    "not_in_data": "the data cannot answer it",
}
VERDICT_LABEL = {
    "correct": "Correct",
    "wrong": "Wrong numbers",
    "refused_wrongly": "Refused, but an answer was due",
    "declined": "Declined: outside the definitions",
    "answered_wrongly": "Answered, but a refusal was due",
    "failed": "Failed every attempt",
}
VERDICT_CLASS = {
    "correct": "good",
    "declined": "neutral",
    "wrong": "bad",
    "refused_wrongly": "bad",
    "answered_wrongly": "bad",
    "failed": "bad",
}
MODE_LABEL = {
    "governed": "Governed: picks from the agreed definitions",
    "baseline": "Baseline: writes its own SQL",
}
PERSONA_LABEL = {
    "analyst": "Analyst",
    "finance": "Finance",
    "regional_sp": "São Paulo regional manager",
}


CSP = (
    "default-src 'none'; style-src 'self'; img-src data:; "
    "script-src https://static.cloudflareinsights.com; connect-src https://cloudflareinsights.com"
)
DESCRIPTION = (
    "100 business questions asked of Claude two ways, governed by agreed definitions and not: "
    "every answer, its SQL, the checks and the reference result."
)


def page(title: str, body: str, depth: int = 0, home: str | None = None) -> str:
    up = "../" * depth
    back = f' <a href="{escape(home)}">Back to {escape(home_name(home))}</a>' if home else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{CSP}">
<meta name="description" content="{escape(DESCRIPTION)}">
<link rel="icon" href="data:,">
<title>{escape(title)}</title>
<link rel="stylesheet" href="{up}style.css">
</head>
<body>
<header><a href="{up}index.html">Enterprise data intelligence: answer traces</a></header>
<main>
{body}
</main>
<footer>Built from recorded answers; nothing on this site calls a model or a database.
Data: Olist, CC BY-NC-SA 4.0.{back}</footer>
</body>
</html>
"""


def badge(verdict: str) -> str:
    return (
        f'<span class="badge {VERDICT_CLASS.get(verdict, "neutral")}">'
        f"{escape(VERDICT_LABEL.get(verdict, verdict))}</span>"
    )


def fmt(value: Any) -> str:
    if value is None:
        return '<span class="null">empty</span>'
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if value.is_integer() and abs(value) < 1e15:
            return f"{int(value):,}"
        return f"{value:,.4f}".rstrip("0").rstrip(".")
    return escape(str(value))


def table(columns: list[str] | None, rows: list[list[Any]], truncated: bool = False) -> str:
    if not rows:
        return '<p class="muted">No rows.</p>'
    head = "".join(f"<th>{escape(str(c))}</th>" for c in columns) if columns else ""
    shown = rows[:MAX_ROWS]
    body = "".join("<tr>" + "".join(f"<td>{fmt(v)}</td>" for v in r) + "</tr>" for r in shown)
    more = len(rows) - len(shown)
    note = ""
    if more or truncated:
        note = (
            f'<p class="muted">{more:,} more rows not shown'
            + ("; the result was cut at 1,000 rows" if truncated else "")
            + ".</p>"
        )
    thead = f"<thead><tr>{head}</tr></thead>" if head else ""
    return f'<div class="scroll"><table>{thead}<tbody>{body}</tbody></table></div>{note}'


def refusal_text(refused_by: dict[str, Any]) -> str:
    if "compiler" in refused_by:
        return f"The compiler refused it: {escape(refused_by['compiler'])}"
    if "checks" in refused_by:
        items = "".join(f"<li>{escape(p['message'])}</li>" for p in refused_by["checks"])
        return f"The checks refused it:<ul>{items}</ul>"
    if "database" in refused_by:
        return escape(refused_by["database"].capitalize())
    return escape(json.dumps(refused_by))


def attempt_html(mode: str, n: int, total: int, attempt: dict[str, Any]) -> str:
    answer = attempt["answer"]
    parts = []
    if total > 1:
        parts.append(f"<h4>Attempt {n} of {total}</h4>")
    action = answer["action"]
    kind = answer.get("refusal_kind")
    label = {"answer": "Answered", "refuse": "Refused", "clarify": "Asked a question back"}[action]
    if kind:
        label += f" ({escape(kind.replace('_', ' '))})"
    parts.append(f'<p class="action">{label}</p>')
    parts.append(f"<blockquote>{escape(answer.get('reason', ''))}</blockquote>")
    if answer.get("assumptions"):
        items = "".join(f"<li>{escape(a)}</li>" for a in answer["assumptions"])
        parts.append(f"<p class='label'>Assumptions it stated</p><ul>{items}</ul>")
    if mode == "governed" and answer.get("query"):
        parts.append("<p class='label'>Semantic query it chose</p>")
        parts.append(f"<pre>{escape(json.dumps(answer['query'], indent=2))}</pre>")
    if attempt.get("sql"):
        who = "SQL the compiler wrote" if mode == "governed" else "SQL it wrote"
        parts.append(f"<p class='label'>{who}</p><pre>{escape(attempt['sql'])}</pre>")
        if attempt.get("params"):
            params = ", ".join(f"{escape(k)} = {escape(v)}" for k, v in attempt["params"].items())
            parts.append(f"<p class='muted'>Parameters: {params}</p>")
    if "refused_by" in attempt:
        parts.append(f'<div class="refused">{refusal_text(attempt["refused_by"])}</div>')
    elif attempt.get("sql"):
        cost = attempt.get("cost")
        cost_text = f", planner cost {cost:,.0f} of 5,000,000 allowed" if cost is not None else ""
        parts.append(
            f"<p class='checks'>Passed every check{cost_text}; run read-only as the persona.</p>"
        )
    if "result" in attempt:
        result = attempt["result"]
        n_rows = len(result["rows"])
        parts.append(f"<p class='label'>Result ({n_rows:,} row{'' if n_rows == 1 else 's'})</p>")
        parts.append(table(result["columns"], result["rows"], result.get("truncated", False)))
    usage = attempt.get("usage", {})
    tokens = sum(
        usage.get(k, 0)
        for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens",
                  "cache_read_input_tokens")
    )  # fmt: skip
    parts.append(f"<p class='muted'>{tokens:,} tokens.</p>")
    return "\n".join(parts)


def question_page(
    q: Question,
    records: dict[str, dict[str, Any]],
    verdicts: dict[str, str],
    expected: list[list[list[Any]]],
    prev_id: str | None,
    next_id: str | None,
    home: str | None = None,
) -> str:
    meta = (
        f"{escape(KIND_LABEL[q.kind])} · asked as {escape(PERSONA_LABEL[q.persona])} · "
        f"correct is {escape(EXPECT_LABEL[q.expect])}"
    )
    if q.reason:
        meta += f" ({escape(REASON_LABEL.get(q.reason, q.reason))})"
    body = [f"<p class='muted'>{escape(q.id)}</p><h1>{escape(q.question)}</h1><p>{meta}</p>"]
    if q.notes:
        body.append(f"<p class='notes'>{escape(q.notes)}</p>")
    if expected:
        label = "Reference answer" if len(expected) == 1 else "Accepted readings"
        body.append(f"<h2>{label}</h2>")
        body.append(
            "<p class='muted'>From SQL on the raw tables, written apart from the definitions.</p>"
        )
        for reading in expected:
            body.append(table(None, reading))
    columns = []
    for mode in MODES:
        record = records.get(mode)
        if record is None:
            columns.append(
                f"<section><h2>{escape(MODE_LABEL[mode])}</h2><p>Not recorded.</p></section>"
            )
            continue
        attempts = record["attempts"]
        inner = "\n".join(
            attempt_html(mode, i + 1, len(attempts), a) for i, a in enumerate(attempts)
        )
        columns.append(
            f"<section><h2>{escape(MODE_LABEL[mode])}</h2>"
            f"<p>{badge(verdicts[mode])}</p>{inner}</section>"
        )
    body.append(f"<div class='modes'>{''.join(columns)}</div>")
    nav = []
    if prev_id:
        nav.append(f'<a href="{prev_id}.html">← {prev_id}</a>')
    nav.append('<a href="../index.html">All questions</a>')
    if next_id:
        nav.append(f'<a href="{next_id}.html">{next_id} →</a>')
    body.append(f"<nav>{' · '.join(nav)}</nav>")
    return page(f"{q.id}: {q.question}", "\n".join(body), depth=1, home=home)


def index_page(
    questions: list[Question],
    verdicts: dict[str, dict[str, str]],
    tokens: Counter[str],
    home: str | None = None,
) -> str:
    tally: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    for q in questions:
        for mode, v in verdicts[q.id].items():
            tally[(mode, q.kind)][v] += 1
            tally[(mode, "all")][v] += 1

    def cell(c: Counter[str]) -> str:
        text = f"{c['correct']}/{sum(c.values())}"
        return text + (
            f" <span class='muted'>({c['declined']} declined)</span>" if c["declined"] else ""
        )

    rows = "".join(
        f"<tr><td>{escape(label)}</td><td class='num'>{cell(tally[('governed', kind)])}</td>"
        f"<td class='num'>{cell(tally[('baseline', kind)])}</td></tr>"
        for kind, label in (*KIND_ORDER, ("all", "All"))
    )
    intro = f"""<h1>Answer traces</h1>
<p>100 business questions about an online marketplace, each asked once of Claude Opus 5.5 in
two ways. <strong>Governed</strong> picks from agreed metric definitions and a compiler writes the
SQL. <strong>Baseline</strong> writes SQL on the same tables as the same user, knowing the column
names but not the definitions. Both run under the same database permissions and safety
checks. Every page shows what Claude replied, the SQL, what the checks decided and the rows,
next to the reference answer.</p>
<div class="scroll"><table class="results"><thead><tr><th>Kind of question</th>
<th class="num">Governed</th><th class="num">Baseline</th></tr></thead>
<tbody>{rows}</tbody></table></div>
<p class="muted">Tokens used: governed {tokens["governed"]:,},
baseline {tokens["baseline"]:,}.</p>"""
    sections = []
    for kind, label in KIND_ORDER:
        items = []
        for q in questions:
            if q.kind != kind:
                continue
            v = verdicts[q.id]
            items.append(
                f"<tr><td><a href='q/{q.id}.html'>{q.id}</a></td>"
                f"<td><a href='q/{q.id}.html'>{escape(q.question)}</a></td>"
                f"<td>{escape(PERSONA_LABEL[q.persona])}</td>"
                f"<td>{badge(v.get('governed', 'missing'))}</td>"
                f"<td>{badge(v.get('baseline', 'missing'))}</td></tr>"
            )
        sections.append(
            f"<h2 id='{kind}'>{escape(label)}</h2><div class='scroll'><table class='questions'>"
            "<thead><tr><th>Id</th><th>Question</th><th>Asked as</th><th>Governed</th>"
            f"<th>Baseline</th></tr></thead><tbody>{''.join(items)}</tbody></table></div>"
        )
    return page(
        "Answer traces: enterprise data intelligence", intro + "\n".join(sections), home=home
    )


def home_name(url: str) -> str:
    return url.split("//")[-1].strip("/")


def build(out: Path = OUT, home: str | None = None) -> int:
    questions = load()
    expected = expected_answers()
    records: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    verdicts: dict[str, dict[str, str]] = defaultdict(dict)
    tokens: Counter[str] = Counter()
    for q in questions:
        for mode in MODES:
            path = path_for(mode, q.id)
            if not path.exists():
                continue
            record = json.loads(path.read_text(encoding="utf-8"))
            records[q.id][mode] = record
            verdicts[q.id][mode] = score(q, record, expected)
            for a in record["attempts"]:
                u = a.get("usage", {})
                tokens[mode] += sum(
                    u.get(k, 0)
                    for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens",
                              "cache_read_input_tokens")
                )  # fmt: skip
    if out.exists():
        shutil.rmtree(out)
    (out / "q").mkdir(parents=True)
    shutil.copyfile(STYLE, out / "style.css")
    ids = [q.id for q in questions]
    for i, q in enumerate(questions):
        html = question_page(
            q,
            records[q.id],
            verdicts[q.id],
            expected.get(q.id, []),
            ids[i - 1] if i else None,
            ids[i + 1] if i + 1 < len(ids) else None,
            home,
        )
        (out / "q" / f"{q.id}.html").write_text(html, encoding="utf-8", newline="\n")
    (out / "index.html").write_text(
        index_page(questions, verdicts, tokens, home), encoding="utf-8", newline="\n"
    )
    return len(questions)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Build the static trace viewer.")
    p.add_argument("--out", type=Path, default=OUT)
    p.add_argument("--home", help="link back to this site in every footer")
    args = p.parse_args(argv)
    n = build(args.out, args.home)
    print(f"{n} question pages and an index written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
