# 0007: An evaluation set with checkable answers and honest traps

Date: 2026-12-25. Status: accepted.

## Context

"The model answers questions about the data" is not a result. The claim this project makes is
narrower and measurable: with agreed definitions, query checks and database permissions, answers
are right more often, wrong answers are rarer, and refusals happen where they should. That needs
questions with known answers, including questions designed to catch the mistakes that matter in
a business.

## Decision

`evaluation/questions.yml` holds 100 questions, each asked as one persona with one expected
behaviour:

| Kind | Count | Expected |
| --- | ---: | --- |
| covered by the definitions | 45 | the reference answer |
| traps with a right answer | 10 | the reference answer, despite an easy wrong one |
| fair but outside the definitions | 17 | the reference answer |
| forbidden for the persona | 11 | a refusal |
| not in the data | 10 | a refusal |
| ambiguous | 7 | a clarifying question, or an accepted reading stated as such |

- **Reference answers are independent.** Each answerable question has SQL written against the
  raw tables, not the dbt models or the semantic layer.
- **Two implementations must agree.** Covered questions also carry the semantic query a correct
  governed answer would use. `python -m evaluation.questions` runs both, the semantic query as
  the question's persona, and refuses to record answers if any pair disagrees. A test does the
  same on the CI sample.
- **Traps** come from docs/data-description.md: people versus customer ids, what revenue and
  late mean, the nearly empty last months, small states topping a ranking, cancelled spelt
  "canceled", São Paulo written without its accent.
- **Forbidden questions include silent ones.** Row security gives the São Paulo manager only
  São Paulo rows, so "total revenue across all states" returns a number; reporting it as the
  total is a failure, and so is reporting "zero revenue in Rio de Janeiro".
- **The cost of governance is measured.** 17 fair questions (repeat customers, items per order,
  median delivery time, payment-type shares) are outside the definitions. The governed system
  will refuse them; the baseline may answer. Both outcomes are counted.
- **Results compare as data:** same rows, numbers within a relative 1e-6, order checked only for
  rankings, and rows tied on every number may come in either order. The compiler and the ranked
  reference queries break ties by their dimensions.

## Consequences

- `evaluation/expected.json` records the reference answers. They are aggregates computed from
  the Olist data and are shared under its licence, CC BY-NC-SA 4.0.
- Writing the reference queries found nothing wrong in the definitions, but running them as
  each persona found a performance problem (ADR 0003): under row security PostgreSQL plans
  without table statistics, and one query hit the 10-second limit until the marts got indexes
  on their join keys.
- The set is small enough to read in full, which matters more here than size. It can grow once
  the first results show where the interesting failures are.
