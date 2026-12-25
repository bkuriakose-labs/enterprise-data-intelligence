# 0009: The question loop, and how answers are scored

Date: 2026-12-26. Status: accepted.

## Context

With definitions, permissions, checks and 100 questions in place, Claude has to be asked the
questions in two ways (ADR 0008) and the answers scored against the reference results
(ADR 0007). Scoring results that people write is not the same as comparing two queries: an answer
can be right but rounded, carry extra columns, or give a rate as a percentage.

## Decision

- **One call per attempt, no tools.** `assistant/ask.py` calls Claude Opus 5.5 through
  `claude -p` at medium effort, with a fixed system prompt, a JSON schema for the reply and no
  tools, sessions or settings. The reply is one of answer, refuse or clarify, always with the
  assumptions made.
  - *Governed* replies with a semantic query, which the compiler turns into SQL. It is told the
    agreed definitions, what each dimension means and its values, the data's date range and
    what is not available.
  - *Baseline* replies with SQL. It is told the marts' tables, columns, types and short value
    lists, and nothing about what the business means by them.
- **Two attempts at most.** If the compiler, the checks or the database refuse the first
  answer, the reason goes back once. Six governed questions needed it; none of the baseline's.
- **Every call is recorded** in `recorded/claude/<mode>/<id>.json`: the reply, token use, the
  SQL, the checks' verdict and the rows. Tests and scoring replay the recordings, so the
  results can be rebuilt without calling Claude: `python -m evaluation.score`.
- **Scoring** (`evaluation/score.py`), the same for both modes. An answer matches the reference
  if some of its columns, in order, give the reference rows. Allowed, after reading every wrong
  answer of the first batch:
  - values rounded to 2 or more decimals;
  - a rate as a percentage (1 decimal or more) in a column named pct or percent;
  - a year as a number instead of its first day;
  - leaving out rows with nothing to report, such as months with no deliveries;
  - one row with each period's figure as a column (August and September side by side) where
    the reference has a row each. Added while writing up the results, when baseline's E049
    turned out to have the right figures and the right caveat in that shape.
- A governed refusal of a question outside the definitions is scored **declined**, not
  wrong: the cost of governance, which this evaluation set out to measure.
- A clarifying question in reply to a forbidden question counts as a refusal if it shows no
  data.

## Changes made after seeing answers

- E010's reference counted any order with a delivery date as delivered. Everywhere else,
  delivered means status delivered (6 orders differ). The reference and its gold semantic query
  were changed to match; both modes are scored against the new reference.
- The scoring allowances above were added after the first batch and applied to every
  recording, both modes.

## Consequences

- Results, one run per question: governed 82 correct, 14 declined, 4 wrong; baseline 70
  correct, 30 wrong. On the 83 questions where the definitions apply or a refusal is due,
  governed made one mistake and the baseline 27.
- The baseline's mistakes are definitions, not SQL: revenue counted on every order status
  instead of delivered orders only, a different meaning of active seller, distinct review ids
  instead of review rows. Each looks right and comes with confident assumptions.
- Governed's one mistake inside the definitions: asked for the best-selling category, it
  returned the top ten by revenue with items sold beside them, instead of asking which was meant
  or naming one.
- Its other three were outside the definitions: active sellers for
  "how many sellers", a full category breakdown for one missing category, and freight and item
  counts for an average it could not compute. Each stated its assumption, but a nearby
  definition answered a different question.
- Token use: governed 562,263 over 106 calls, baseline 453,995 over 100, about 5,000 per call.
- Limits: one run per question, so no measure of how much answers vary between runs. The
  questions and the definitions were written by the same person, so the definitions fit the
  questions better than they would fit a stranger's.
