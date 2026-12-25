"""Cut the small sample the tests run on: ``python -m ingestion.olist.sample``.

CI cannot download the full dataset on every push, so a few hundred orders are kept in
``sample-data/olist``. The cut is deterministic: orders whose id starts with ``00``, plus a few
orders chosen for each trap in docs/data-description.md, so the models are tested on the mess and
not only on clean rows. Every row that the chosen orders refer to comes with them. The sample is
part of the Olist dataset and keeps its licence, CC BY-NC-SA 4.0.
"""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path

from ingestion.olist.download import DEFAULT_DIR, fetch

OUT = Path("sample-data/olist")
PER_TRAP = 8
GEO_PER_PREFIX = 3


def read(folder: Path, name: str) -> tuple[list[str], list[dict[str, str]]]:
    with (folder / name).open(encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        return list(r.fieldnames or []), list(r)


def write(out: Path, name: str, columns: list[str], rows: list[dict[str, str]]) -> None:
    with (out / name).open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, columns, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def first(ids, n: int = PER_TRAP) -> set[str]:
    return set(sorted(ids)[:n])


def cut(folder: Path, out: Path = OUT) -> dict[str, int]:
    t = {
        n: read(folder, f"olist_{n}_dataset.csv")
        for n in (
            "orders",
            "order_items",
            "order_payments",
            "order_reviews",
            "customers",
            "products",
            "sellers",
            "geolocation",
        )
    }
    orders = t["orders"][1]
    items_by = defaultdict(list)
    for x in t["order_items"][1]:
        items_by[x["order_id"]].append(x)
    pays_by = defaultdict(list)
    for x in t["order_payments"][1]:
        pays_by[x["order_id"]].append(x)
    customer = {x["customer_id"]: x for x in t["customers"][1]}

    chosen = {o["order_id"] for o in orders if o["order_id"].startswith("00")}
    # Traps, a few orders each.
    chosen |= first(o["order_id"] for o in orders if not items_by[o["order_id"]])
    chosen |= first(o["order_id"] for o in orders if o["order_status"] == "canceled")
    chosen |= {
        o["order_id"]
        for o in orders
        if o["order_status"] == "delivered" and not o["order_delivered_customer_date"]
    }
    mismatch = []
    for o in orders:
        i, p = items_by[o["order_id"]], pays_by[o["order_id"]]
        total = sum(float(x["price"]) + float(x["freight_value"]) for x in i)
        if i and p and abs(total - sum(float(x["payment_value"]) for x in p)) > 0.01:
            mismatch.append(o["order_id"])
    chosen |= first(mismatch)
    by_person = defaultdict(list)
    for o in orders:
        by_person[customer[o["customer_id"]]["customer_unique_id"]].append(o["order_id"])
    for person in first(p for p, ids in by_person.items() if len(ids) > 1):
        chosen |= set(by_person[person])
    review_orders = defaultdict(set)
    for r in t["order_reviews"][1]:
        review_orders[r["review_id"]].add(r["order_id"])
    for review in first(r for r, ids in review_orders.items() if len(ids) > 1):
        chosen |= review_orders[review]
    late_same_day = [
        o["order_id"]
        for o in orders
        if o["order_delivered_customer_date"][:10] == o["order_estimated_delivery_date"][:10]
    ]
    chosen |= first(late_same_day)
    no_category = {p["product_id"] for p in t["products"][1] if not p["product_category_name"]}
    chosen |= first(x["order_id"] for x in t["order_items"][1] if x["product_id"] in no_category)

    keep = {
        "orders": [o for o in orders if o["order_id"] in chosen],
        "order_items": [x for x in t["order_items"][1] if x["order_id"] in chosen],
        "order_payments": [x for x in t["order_payments"][1] if x["order_id"] in chosen],
        "order_reviews": [x for x in t["order_reviews"][1] if x["order_id"] in chosen],
    }
    customer_ids = {o["customer_id"] for o in keep["orders"]}
    keep["customers"] = [x for x in t["customers"][1] if x["customer_id"] in customer_ids]
    product_ids = {x["product_id"] for x in keep["order_items"]}
    seller_ids = {x["seller_id"] for x in keep["order_items"]}
    keep["products"] = [x for x in t["products"][1] if x["product_id"] in product_ids]
    keep["sellers"] = [x for x in t["sellers"][1] if x["seller_id"] in seller_ids]
    prefixes = {x["customer_zip_code_prefix"] for x in keep["customers"]} | {
        x["seller_zip_code_prefix"] for x in keep["sellers"]
    }
    seen = defaultdict(int)
    keep["geolocation"] = []
    for x in t["geolocation"][1]:
        prefix = x["geolocation_zip_code_prefix"]
        if prefix in prefixes and seen[prefix] < GEO_PER_PREFIX:
            seen[prefix] += 1
            keep["geolocation"].append(x)

    out.mkdir(parents=True, exist_ok=True)
    counts = {}
    for name, rows in keep.items():
        write(out, f"olist_{name}_dataset.csv", t[name][0], rows)
        counts[name] = len(rows)
    columns, rows = read(folder, "product_category_name_translation.csv")
    write(out, "product_category_name_translation.csv", columns, rows)
    counts["product_category_name_translation"] = len(rows)
    return counts


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Cut the test sample from the full dataset.")
    p.add_argument("--out", type=Path, default=OUT)
    args = p.parse_args(argv)
    for name, n in cut(fetch(DEFAULT_DIR), args.out).items():
        print(f"{name:<36}{n:>7,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
