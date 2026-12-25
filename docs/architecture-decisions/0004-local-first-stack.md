# 0004: Local-first stack, few moving parts

Date: 2026-12-25. Status: accepted.

## Context

Everything must run on a laptop with 8 GB of RAM, with one command, at no cost. Every component
added is one more thing to explain and keep working.

## Decision

- **Warehouse:** PostgreSQL. dbt builds staging models (renamed, typed, cleaned) and marts
  (orders, items, payments, reviews, customers, sellers), with dbt tests.
- **Semantic layer:** metrics, dimensions and joins in YAML, each with a written definition. The
  model is given these instead of the raw schema.
- **SQL checks:** sqlglot parses every query before it runs.
- **Service:** FastAPI locally; the public demo is a static page that replays recordings.
- **Not used:** LangGraph, because a small loop of our own (write SQL, check, one retry, run,
  answer) is easier to record and replay; Snowflake, because it has no local version and dbt
  makes a later move straightforward; embeddings and vector search, because the definitions fit
  in the prompt. Each is reconsidered if that stops being true.

## Consequences

- One `docker compose up` starts PostgreSQL; dbt and the service run from the virtual
  environment.
- v2 adds cost and latency benchmarks, OpenTelemetry, and Airflow for the dbt build.
