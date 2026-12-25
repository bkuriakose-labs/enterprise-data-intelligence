# Enterprise data intelligence

Ask a business question in plain English and get an answer you can check: built only from agreed
metric definitions, limited to the data you are allowed to see, and shown with the SQL and the
checks behind it.

> **Status: week 1 of 8.** The dataset is downloaded, verified, described and loaded into
> PostgreSQL, with dbt models and 39 data tests. Next: the semantic layer and permissions.

## The problem

Business users wait on analysts for every data question. Tools that let a language model write
SQL directly remove the wait but add new risks: two people asking about "revenue" get different
numbers, a query quietly reads data its user should not see, and a wrong answer looks exactly as
confident as a right one.

This project measures how far governance closes that gap. The same set of about 100 questions,
each with a known correct result, goes through two systems:

- **Governed:** the model sees agreed metric definitions, every query is checked before it runs,
  and the database enforces each user's permissions.
- **Baseline:** the model sees only the raw tables.

Both are scored on correct answers, wrong refusals, and answers that are confidently wrong. The
set includes trap questions: things the data cannot answer (there is no cost data, so no profit),
ambiguous ones (revenue with or without freight), and ones the asking role must be refused.

## Data

About 100,000 real, anonymised orders from Olist, a Brazilian marketplace, September 2016 to
October 2018: orders, items, payments, reviews, customers, sellers and products. The data is
published on [Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) under
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) and is not stored in this
repo.

```
python -m ingestion.olist.download    # 44.7 MB, checked against a recorded SHA-256
```

[docs/data-description.md](docs/data-description.md) lists the tables and the places where a
plausible query gives the wrong answer. Two examples: `customer_id` is new for every order, so
counting it overstates customers by 3,345; and item prices plus freight differ from payments for
303 orders, so "revenue" needs a definition.

## Warehouse

`python -m ingestion.olist.load` copies the nine files into PostgreSQL as text, unchanged, in
about 9 seconds. dbt turns them into typed staging views and these marts
([ADR 0005](docs/architecture-decisions/0005-raw-text-and-dbt-models.md)):

| Table | One row per |
| --- | --- |
| `fct_orders` | order: status, dates, item, freight and payment totals, late or not |
| `fct_order_items` | item sold, with product, seller and price |
| `fct_payments` | payment towards an order |
| `fct_reviews` | review and order (a review id can cover several orders) |
| `dim_customers` | person, not order: 96,096 people behind 99,441 customer ids |
| `dim_sellers` | seller |
| `dim_products` | product, with its category in English where there is one |

39 dbt tests check keys, relationships, allowed values and the traps above. CI builds everything
on a 434-order sample chosen to include each trap.

## Design

| Part | Choice |
| --- | --- |
| Warehouse | PostgreSQL, with dbt staging models and marts |
| Definitions | Metrics, dimensions and joins in YAML, each with a written definition |
| Permissions | PostgreSQL roles, column grants and row-level security ([ADR 0003](docs/architecture-decisions/0003-permissions-in-the-database.md)) |
| Query checks | sqlglot: read-only, allowed tables and columns only, row and cost limits |
| Language model | Claude Opus 5.5 through Claude Code, each answer recorded once and replayed ([ADR 0002](docs/architecture-decisions/0002-claude-through-claude-code-recorded.md)) |
| Trace | Every question, attempt, check and answer stored for audit |

Decisions are recorded in [docs/architecture-decisions](docs/architecture-decisions).

## Run it

Python 3.12 and Docker.

```
python -m venv .venv
.venv\Scripts\activate            # Windows; on macOS or Linux: source .venv/bin/activate
pip install -r requirements-dev.txt -r requirements-warehouse.txt
docker compose up -d --wait        # PostgreSQL on 127.0.0.1:5433
python -m ingestion.olist.load     # downloads and checks the data first if needed
dbt build --project-dir warehouse --profiles-dir warehouse
pytest -q                          # unit tests; EDI_STACK=1 adds the warehouse build on the sample
```

## Roadmap

**v1 (weeks 1 to 5)**
- [x] Dataset download with checksum; data description
- [x] PostgreSQL load; dbt staging models and marts with tests
- [ ] Semantic layer: metrics, dimensions, joins
- [ ] Roles, column grants and row-level security
- [ ] Evaluation set of about 100 questions with correct results, including traps
- [ ] Query checks and the question loop with Claude
- [ ] Evaluation: governed system against the raw-schema baseline
- [ ] Trace viewer and live demo; demo video

**v2 (weeks 6 to 8)**
- [ ] Cost and latency per question; OpenTelemetry
- [ ] Regression run when the schema changes; Airflow for the dbt build

## Data credit

Olist, Brazilian E-Commerce Public Dataset by Olist, Kaggle, CC BY-NC-SA 4.0.
