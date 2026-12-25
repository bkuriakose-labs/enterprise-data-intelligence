# 0001: Real marketplace orders from Olist

Date: 2026-12-25. Status: accepted.

## Context

A natural-language analytics system is only convincing on data with real mess in it: orders
that never finished, customers who appear under several ids, money that adds up two ways. A
synthetic dataset hides exactly the problems this project has to show it handles. The fraud
project's weakest point was its simulated data.

## Decision

Use Olist's Brazilian e-commerce dataset: about 100,000 anonymised orders from 2016 to 2018 in
nine linked tables (Kaggle `olistbr/brazilian-ecommerce`, CC BY-NC-SA 4.0).

- The archive is downloaded by a script and checked against a recorded SHA-256.
- The data is never committed. Share-alike applies to anything derived from it, so any excerpt
  kept for tests carries the same licence and says so.
- Microsoft's AdventureWorks was rejected: open, but invented, and well known enough that a model
  may have memorised it. A generated SaaS company was rejected because it is synthetic.

## Consequences

- The use is non-commercial (a portfolio), which the licence allows.
- Product categories and review text are in Portuguese; a translation file covers categories.
- The data ends in October 2018 and thins out at both ends (docs/data-description.md), which
  becomes part of the evaluation rather than something to hide.
