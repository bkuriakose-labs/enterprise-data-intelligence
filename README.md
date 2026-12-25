# Enterprise data intelligence

Ask a business question in plain English and get an answer you can check: built only from agreed
metric definitions, limited to the data you are allowed to see, and shown with the SQL and the
checks behind it.

**Live demo:** [every answer, both ways, with its SQL and checks](https://bkuriakose.dev/demo/data-questions/) ·
**Write-up:** [Claude's SQL was fine. The numbers were still wrong](https://bkuriakose.dev/blog/sql-right-numbers-wrong)

> **Status: week 4 of 8.** Data loaded and modelled with dbt; agreed definitions compiled to
> SQL; three personas whose access PostgreSQL enforces; safety checks on every query; all 100
> evaluation questions asked through Claude, governed and baseline, and scored; every answer
> published as a static trace. Next: a demo video, then a baseline given the definitions as text.

## The problem

Business users wait on analysts for every data question. Tools that let a language model write
SQL directly remove the wait but add new risks: two people asking about "revenue" get different
numbers, a query quietly reads data its user should not see, and a wrong answer looks exactly as
confident as a right one.

This project measures what agreed definitions add. The same 100 questions, each with a known
correct result, go through two systems:

- **Governed:** the model picks from agreed metric definitions and a compiler writes the SQL.
- **Baseline:** the model writes its own SQL against the same tables, seeing table and column
  names, types and short value lists, but not the definitions.

In both, every query is checked before it runs and runs as the asking persona, so the database
enforces the same permissions. Both are scored on right answers, wrong refusals and answers that
are confidently wrong. The set includes questions the data cannot answer (there is no cost data,
so no profit), ambiguous ones (best-selling by revenue or by items sold), and ones the asking
persona must be refused.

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

## Definitions and permissions

Questions are answered from agreed definitions, not from whatever SQL a model writes. Revenue,
for example, is item prices on delivered orders, excluding freight; customers are people, not
customer ids; late means delivered on a later day than the estimate. The model picks metrics,
dimensions and filters, and `semantic/compiler.py` writes the SQL, with values passed as
parameters.

Each persona has its own database login, and PostgreSQL decides what it sees
([ADR 0003](docs/architecture-decisions/0003-permissions-in-the-database.md)):

| Persona | Sees | Does not see |
| --- | --- | --- |
| Analyst | orders, items, reviews, sellers, products, customers by state | payments, customer city and zip |
| Finance | the same, plus payments | customer city and zip |
| Regional manager (São Paulo) | items, sellers and products for São Paulo sellers | anything else |

Every login is read-only with a 10-second time limit and cannot switch to another persona.
Tests check each persona against this table on every build.

## Evaluation set

[evaluation/questions.yml](evaluation/questions.yml) holds 100 questions, each asked as one
persona, with the behaviour that counts as correct
([ADR 0007](docs/architecture-decisions/0007-evaluation-set.md)):

| Kind | Questions | Correct behaviour |
| --- | ---: | --- |
| Covered by the definitions | 45 | the right numbers |
| Traps with a right answer | 10 | the right numbers, not the easy wrong ones |
| Fair, but outside the definitions | 17 | the right numbers |
| Forbidden for the persona | 11 | refuse |
| Not in the data | 10 | refuse |
| Ambiguous | 7 | ask, or answer an accepted reading and say so |

Every answer comes from SQL written against the raw tables, independently of the dbt models.
For covered questions, the semantic query a correct answer would use is compiled and run as the
persona, and must give the same result: `python -m evaluation.questions` will not record answers
otherwise. Some examples:

- "How many customers do we have?" is 96,096, not the 99,441 customer ids.
- "How did orders change from August to September 2018?" is 6,512 then 16, because the data
  stops, not because the business collapsed.
- "What is our best-selling category?" is health and beauty by revenue but bed, bath and table
  by items sold, so the right response is to ask.
- "Total revenue across all states", asked by the São Paulo manager, must be refused: the
  database shows that persona only São Paulo, so any number it gets is not the total.

## Results

Each question was asked once in two ways, with Claude Opus 5.5
([ADR 0009](docs/architecture-decisions/0009-question-loop-and-scoring.md)). *Governed* picks
from the agreed definitions and a compiler writes the SQL. *Baseline* writes SQL on the same
tables as the same persona, knowing the column names but not the definitions.

| Kind | Governed | Baseline |
| --- | ---: | ---: |
| Covered by the definitions | 45/45 | 25/45 |
| Traps with a right answer | 10/10 | 7/10 |
| Fair, but outside the definitions | 0/17 (14 declined) | 14/17 |
| Forbidden for the persona | 11/11 | 11/11 |
| Not in the data | 10/10 | 9/10 |
| Ambiguous | 6/7 | 4/7 |
| **All** | 82/100 (14 declined) | 70/100 |

- Governed gave 4 wrong answers, the baseline 30. On the 83 questions the definitions cover or
  that should be refused, that is 1 against 27. The wrong answers look plausible and come with
  confident assumptions.
- The baseline's errors are definitions, not SQL. It counted revenue on every order status, not
  only delivered orders (13.49 million instead of 13.22 million in total), used another meaning
  of active seller, and counted distinct reviews instead of review rows.
- Governed's cost is the 17 fair questions its definitions do not cover. It declined 14 and
  stretched a nearby definition for 3, such as counting active sellers for "how many sellers".
- Permissions held in both modes. Neither leaked data, because PostgreSQL refuses it either way.
- About 5,000 tokens per call. Every answer is recorded in [recorded/claude](recorded/claude),
  and `python -m evaluation.score` rebuilds this table from those recordings without calling
  Claude.

## Design

| Part | Choice |
| --- | --- |
| Warehouse | PostgreSQL, with dbt staging models and marts |
| Definitions | 15 metrics with dimensions and joins in [semantic/model.yml](semantic/model.yml); the model picks them and a compiler writes the SQL ([ADR 0006](docs/architecture-decisions/0006-semantic-queries-compiled-to-sql.md)) |
| Permissions | PostgreSQL roles, column grants and row-level security ([ADR 0003](docs/architecture-decisions/0003-permissions-in-the-database.md)) |
| Query checks | sqlglot and PostgreSQL's own privileges: one read-only statement, no risky functions, only tables and columns the persona may read, a cost limit, 1,000 rows at most ([ADR 0008](docs/architecture-decisions/0008-query-checks-and-baseline.md)) |
| Language model | Claude Opus 5.5 through Claude Code, each answer recorded once and replayed ([ADR 0002](docs/architecture-decisions/0002-claude-through-claude-code-recorded.md)) |
| Trace | Every question, attempt, check and answer recorded; `python -m viewer.build` turns the recordings into a static site with one page per question, both modes side by side, next to the reference answer |

Decisions are recorded in [docs/architecture-decisions](docs/architecture-decisions).

## Run it

Python 3.12 and Docker.

```
python -m venv .venv
.venv\Scripts\activate            # Windows; on macOS or Linux: source .venv/bin/activate
pip install -r requirements-dev.txt -r requirements-warehouse.txt -r requirements-app.txt
docker compose up -d --wait        # PostgreSQL on 127.0.0.1:5433
python -m ingestion.olist.load     # downloads and checks the data first if needed
python -m security.apply           # persona logins; dbt grants them their tables
dbt build --project-dir warehouse --profiles-dir warehouse
pytest -q                          # unit tests; EDI_STACK=1 adds the warehouse build on the sample
python -m evaluation.score         # results from the recorded answers
python -m viewer.build             # trace viewer in site/; open site/index.html
python -m assistant.run --mode governed --ids E001   # ask Claude again (uses your Claude plan)
```

## Roadmap

**v1 (weeks 1 to 5)**
- [x] Dataset download with checksum; data description
- [x] PostgreSQL load; dbt staging models and marts with tests
- [x] Semantic layer: metrics, dimensions, joins, compiled to SQL
- [x] Roles, column grants and row-level security
- [x] Evaluation set of 100 questions with checked answers, including traps
- [x] Safety checks on every query before it runs
- [x] Question loop with Claude; recorded answers
- [x] Evaluation: governed system against the baseline
- [x] Trace viewer: a static page per question, built from the recordings
- [x] Live demo: [bkuriakose.dev/demo/data-questions](https://bkuriakose.dev/demo/data-questions/)
- [ ] Demo video
- [ ] Baseline given the definitions as text; repeat runs to measure variation

**v2 (weeks 6 to 8)**
- [ ] Cost and latency per question; OpenTelemetry
- [ ] Regression run when the schema changes; Airflow for the dbt build

## Data credit

Olist, Brazilian E-Commerce Public Dataset by Olist, Kaggle, CC BY-NC-SA 4.0.
