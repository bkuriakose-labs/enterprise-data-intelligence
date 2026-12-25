# 0003: Permissions enforced by the database

Date: 2026-12-25. Status: accepted.

## Context

Different people may see different data: finance sees payments, a regional manager sees only
their region's sellers, nobody outside a small group sees where customers live. An instruction in
a prompt is not a control: a model can be talked round, or simply make a mistake.

## Decision

- Each persona has a PostgreSQL role with read-only access to the marts it may use.
- Columns are restricted with grants and rows with row-level security.
- Every generated query runs under the asking user's role, inside a read-only transaction with a
  statement timeout. A check before running refuses tables and columns the role cannot see, so
  the user gets a clear refusal instead of a database error.

## Consequences

- A query the model gets wrong still cannot return data the user may not see.
- The evaluation includes questions each role must be refused, and counts any leak as a failure.
- The roles and policies live in versioned SQL migrations and are tested.
