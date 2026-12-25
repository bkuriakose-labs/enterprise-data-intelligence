# 0005: Raw tables as text, every rule in dbt

Date: 2026-12-25. Status: accepted.

## Context

The data has to be loaded once, faithfully, and then shaped into tables a language model and a
semantic layer can use. Several Olist columns hide decisions: what counts as a customer, as
revenue, as a late delivery. Those decisions must be visible and tested, not buried in a loader.

## Decision

- **Load:** `ingestion/olist/load.py` copies each CSV into the `raw` schema with PostgreSQL's
  `COPY`, every column as text, exactly as the file has it. Each table is replaced inside one
  transaction and its row count is checked against the file. The full dataset loads in about
  9 seconds.
- **Staging (views):** one model per file: typed columns, plain names (the source's
  `product_name_lenght` becomes `name_length`), English categories where a translation exists.
  The estimated delivery date becomes a date, because it never has a time of day.
- **Marts (tables):** `fct_orders`, `fct_order_items`, `fct_payments`, `fct_reviews`,
  `dim_customers`, `dim_sellers`, `dim_products`.
  - `dim_customers` has one row per person (`customer_unique_id`), not per order.
  - `fct_orders` keeps money in its parts (items, freight, payments) instead of choosing one
    "revenue"; the semantic layer will define it.
  - An order is late when it arrives on a later day than the estimate.
- **Tests:** keys unique and present, relationships between marts, accepted values, no negative
  money, one customer row per person, no order lost or duplicated by the joins. 39 tests, all
  passing on the full data.
- **CI:** a committed sample of 434 orders, cut deterministically and chosen to include every
  trap in docs/data-description.md, is loaded into a separate test database and built with all
  dbt tests on every push. The sample keeps the dataset's licence, CC BY-NC-SA 4.0.

## Consequences

- Changing a rule (a definition of late, say) is a reviewed change to one SQL file, with tests.
- The test database is separate, so running the tests never overwrites the full local data.
- dbt's anonymous usage reporting is turned off.
