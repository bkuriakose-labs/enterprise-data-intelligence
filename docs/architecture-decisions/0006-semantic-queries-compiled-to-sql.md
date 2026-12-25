# 0006: The model picks definitions; a compiler writes the SQL

Date: 2026-12-25. Status: accepted.

## Context

The plan was to show the model the metric definitions and let it write SQL, then check that
SQL. A check can confirm a query is safe, but not that it used the agreed definition: a query
that sums prices on every order, not only delivered ones, is safe and wrong. Writing the
definitions into the SQL ourselves removes that whole class of error.

## Decision

- `semantic/model.yml` holds the definitions: three fact tables (orders, items, reviews), their
  dimensions and joins, 15 metrics with written descriptions and units, and a list of what is
  not in the data (profit, marketing, stock, returns, web traffic, customer identity).
- On the governed path the model answers with a semantic query: metrics, dimensions, a time
  range and grain, filters, order and limit. It never writes SQL.
- `semantic/compiler.py` turns that into SQL. Each metric's filter goes inside its aggregate,
  so metrics with different filters share one query. Dates and filter values are parameters,
  never pasted into the SQL. Joins are added only when a field needs them. All metrics in a
  query must come from one fact table.
- Anything outside the definitions is refused with the reason: an unknown metric, a metric
  listed as not in the data, a dimension the fact does not have.
- The baseline in the evaluation still writes raw SQL against the raw tables, to measure what
  this adds.

## Definitions worth knowing

- **Revenue** is item prices on delivered orders, excluding freight. Freight, gross merchandise
  value (prices plus freight, all orders except cancelled and unavailable) and payments are
  separate metrics.
- **Delivered orders** go by status (96,478), the same filter revenue uses, so revenue per
  order adds up. Delivery-time metrics also need a delivery date, which 8 of them lack.
- **Customers** are people (`customer_unique_id`), not customer ids.
- **Late** means delivered on a later day than the estimate.
- **Review score** is averaged per review and order; a review covering two orders counts twice.

## Consequences

- Every answer on the governed path uses the agreed definitions by construction.
- Coverage is limited to what the definitions express; a question that needs a metric across two
  fact tables is refused for now. The evaluation measures how often that happens.
- Tests compile every metric with every dimension of its fact and run it, and compare four
  metrics with hand-written SQL on the raw data.
- The database still enforces permissions on the compiled SQL (ADR 0003); finance-only
  metrics fail for the analyst at the database even if nothing else stops them.
