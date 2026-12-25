# Olist sample

434 orders and every row they refer to, cut from the Olist dataset by
`python -m ingestion.olist.sample` so the tests can run without downloading the full archive.
Besides orders whose id starts with `00`, it holds a few orders for each trap in
[docs/data-description.md](../../docs/data-description.md): orders with no items, cancelled
orders, delivered orders with no delivery date, payments that differ from items plus freight,
people with several orders, review ids shared by several orders, deliveries on the estimated
day, and products with no category.

Source: Olist, [Brazilian E-Commerce Public Dataset by
Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), Kaggle. This sample is
part of that dataset and is shared under the same licence,
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). It is not covered by any
other licence in this repository.
