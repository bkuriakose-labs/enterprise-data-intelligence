# The Olist data

Olist ran a marketplace that let small Brazilian shops sell through large online stores. In 2018
it published about 100,000 of its orders, anonymised, on Kaggle
([olistbr/brazilian-ecommerce](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)),
under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Company names in
review text were replaced with Game of Thrones house names.

`python -m ingestion.olist.download` fetches the archive (44.7 MB, SHA-256 `967e41e0…`) and
checks it. Everything below was measured on that archive on 25 December 2026.

## Tables

| File | Rows | One row per |
| --- | ---: | --- |
| `olist_orders_dataset.csv` | 99,441 | order: status and five timestamps, from purchase to delivery |
| `olist_order_items_dataset.csv` | 112,650 | item in an order: product, seller, price, freight |
| `olist_order_payments_dataset.csv` | 103,886 | payment towards an order: type, instalments, value |
| `olist_order_reviews_dataset.csv` | 99,224 | review: score 1 to 5, optional title and comment (Portuguese) |
| `olist_customers_dataset.csv` | 99,441 | customer of one order: zip prefix, city, state |
| `olist_sellers_dataset.csv` | 3,095 | seller: zip prefix, city, state |
| `olist_products_dataset.csv` | 32,951 | product: category (Portuguese), size, weight, photo count |
| `product_category_name_translation.csv` | 71 | category name in Portuguese and English |
| `olist_geolocation_dataset.csv` | 1,000,163 | zip prefix and a latitude and longitude near it |

Orders link to items, payments, reviews and customers by `order_id`; items link to products and
sellers.

## What makes questions hard

These are the places where a plausible query gives the wrong answer. Several become trap
questions in the evaluation set.

- **Customers are counted twice.** `customer_id` is new for every order, so it has 99,441
  values. The person is `customer_unique_id`: 96,096 people. "How many customers" counted with
  `customer_id` is wrong by 3,345.
- **Revenue has more than one answer.** Item prices plus freight differ from the payments by
  more than one centavo for 303 of the 98,666 orders that have both, and freight is 14.2% of
  item prices plus freight (R$ 2.25 million of R$ 15.84 million). Revenue needs a written
  definition.
- **The data trails off.** 2016 has 329 orders, September and October 2018 only 20. Any
  "last month" or growth question near the end compares against an almost empty month.
- **Not every order finished.** 96,478 orders are delivered; the rest are shipped, cancelled
  (625), unavailable (609) or still in progress. 775 orders have no items at all, 1 has no
  payment, and 8 marked delivered have no delivery date.
- **Reviews are not one per order.** 547 orders have more than one review, and 789 review ids
  appear on more than one row (814 extra rows). Averaging scores per order and per review gives
  different results.
- **Categories are incomplete.** 610 products have no category, and 2 categories
  (`pc_gamer`, `portateis_cozinha_e_preparadores_de_alimentos`) have no English name.
- **Column names have typos.** `product_name_lenght` and `product_description_lenght` are spelt
  that way in the source; the staging models rename them.
- **What is not there.** There is no cost data, so no profit or margin; no marketing data; no
  stock levels. Questions about these must be refused, not guessed.
- **"Late" needs a definition too.** The estimated delivery date has no time of day. Counting
  an order late when it arrived on a later day gives 6,535; comparing the delivery moment with
  midnight on the estimated date also counts same-day deliveries and gives 7,827. The marts use
  the first.
- **Timestamps are not always in order.** 23 orders were delivered before they were handed to
  the carrier.
- The translation file starts with a byte-order mark; the others do not.

## Personal data

The data is anonymised: customers and sellers are hashed ids with a zip prefix, city and state.
Even so, the access rules treat customer location as restricted, so the permission tests have a
realistic target.
