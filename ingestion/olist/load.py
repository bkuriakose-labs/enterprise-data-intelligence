"""Load the Olist CSV files into PostgreSQL: ``python -m ingestion.olist.load``.

Each file becomes one table in the ``raw`` schema, every column as text, exactly as the file
has it: types, renames and cleaning belong to the dbt staging models, where they are visible and
tested. A table is replaced inside one transaction, so a failed load leaves the previous copy in
place. After loading, each table's row count is compared with the file's, and the load is
recorded in ``raw.loads``.
"""

from __future__ import annotations

import argparse
import csv
import io
import os
from pathlib import Path

import psycopg
from psycopg import sql

from ingestion.olist.download import DEFAULT_DIR, FILES, fetch

DSN = os.environ.get("EDI_DSN", "postgresql://edi:edi-local-only@127.0.0.1:5433/edi")

TABLES = {
    "olist_customers_dataset.csv": "customers",
    "olist_geolocation_dataset.csv": "geolocation",
    "olist_order_items_dataset.csv": "order_items",
    "olist_order_payments_dataset.csv": "order_payments",
    "olist_order_reviews_dataset.csv": "order_reviews",
    "olist_orders_dataset.csv": "orders",
    "olist_products_dataset.csv": "products",
    "olist_sellers_dataset.csv": "sellers",
    "product_category_name_translation.csv": "product_category_name_translation",
}


class LoadError(RuntimeError):
    pass


def header(path: Path) -> list[str]:
    """Column names from the first line; the translation file starts with a byte-order mark."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        return next(csv.reader(f))


def count_rows(path: Path) -> int:
    """Data rows as a CSV reader sees them (review text spans lines inside quotes)."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        return sum(1 for _ in csv.reader(f)) - 1


def load_table(conn: psycopg.Connection, path: Path, table: str) -> int:
    columns = header(path)
    target = sql.Identifier("raw", table)
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(sql.SQL("drop table if exists {}").format(target))
        cur.execute(
            sql.SQL("create table {} ({})").format(
                target,
                sql.SQL(", ").join(sql.SQL("{} text").format(sql.Identifier(c)) for c in columns),
            )
        )
        copy = sql.SQL("copy {} from stdin with (format csv, header true)").format(target)
        with path.open("rb") as f, cur.copy(copy) as cp:
            cp.write(f.read(1 << 20).removeprefix(b"\xef\xbb\xbf"))
            while block := f.read(1 << 20):
                cp.write(block)
        cur.execute(sql.SQL("select count(*) from {}").format(target))
        loaded = cur.fetchone()[0]
        expected = count_rows(path)
        if loaded != expected:
            raise LoadError(f"raw.{table}: loaded {loaded} rows, file has {expected}")
        cur.execute(
            "insert into raw.loads (table_name, file_name, row_count) values (%s, %s, %s)",
            (table, path.name, loaded),
        )
    return loaded


def load(dsn: str, folder: Path, expected: dict[str, int] | None = None) -> dict[str, int]:
    """Load every file in ``folder``; ``expected`` row counts are checked when given."""
    counts = {}
    with psycopg.connect(dsn) as conn:
        conn.execute("create schema if not exists raw")
        conn.execute(
            "create table if not exists raw.loads (table_name text not null, file_name text not"
            " null, row_count bigint not null, loaded_at timestamptz not null default now())"
        )
        conn.commit()
        for name, table in TABLES.items():
            path = folder / name
            if not path.exists():
                raise LoadError(f"missing {path}")
            counts[table] = load_table(conn, path, table)
            if expected and counts[table] != expected[name]:
                raise LoadError(f"raw.{table}: {counts[table]} rows, expected {expected[name]}")
    return counts


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Load the Olist files into PostgreSQL.")
    p.add_argument("--dir", type=Path, help="folder of CSV files (default: the verified download)")
    p.add_argument("--dsn", default=DSN)
    args = p.parse_args(argv)
    if args.dir:
        counts = load(args.dsn, args.dir)
    else:
        counts = load(args.dsn, fetch(DEFAULT_DIR), expected=FILES)
    width = max(map(len, counts))
    out = io.StringIO()
    for table, n in counts.items():
        out.write(f"raw.{table:<{width}}  {n:>9,}\n")
    print(out.getvalue(), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
