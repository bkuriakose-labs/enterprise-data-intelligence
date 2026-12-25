"""Download and verify the Olist dataset: ``python -m ingestion.olist.download``.

Olist's Brazilian e-commerce dataset (Kaggle ``olistbr/brazilian-ecommerce``, CC BY-NC-SA 4.0)
holds about 100,000 anonymised marketplace orders from September 2016 to October 2018. The
archive is checked against a known SHA-256 so every run works on exactly the same data, then
extracted next to it. The data is never committed: the licence's share-alike terms apply to
anything derived from it.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import urllib.request
import zipfile
from pathlib import Path

URL = "https://www.kaggle.com/api/v1/datasets/download/olistbr/brazilian-ecommerce"
SHA256 = "967e41e04fc306fe604e2a693f488995a8b41e5047418f8a5c8e4abd6deca784"
ARCHIVE = "olist.zip"
DEFAULT_DIR = Path("data/raw")

# Rows per file in the verified archive, measured on 2026-12-25.
FILES = {
    "olist_customers_dataset.csv": 99_441,
    "olist_geolocation_dataset.csv": 1_000_163,
    "olist_order_items_dataset.csv": 112_650,
    "olist_order_payments_dataset.csv": 103_886,
    "olist_order_reviews_dataset.csv": 99_224,
    "olist_orders_dataset.csv": 99_441,
    "olist_products_dataset.csv": 32_951,
    "olist_sellers_dataset.csv": 3_095,
    "product_category_name_translation.csv": 71,
}


class ChecksumError(RuntimeError):
    pass


def sha256_of(path: Path, chunk: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(chunk):
            digest.update(block)
    return digest.hexdigest()


def verify(path: Path, expected: str = SHA256) -> None:
    actual = sha256_of(path)
    if actual != expected:
        raise ChecksumError(f"{path} has SHA-256 {actual}, expected {expected}")


def fetch(target_dir: Path = DEFAULT_DIR, url: str = URL, expected: str = SHA256) -> Path:
    """The folder holding the extracted CSV files, downloading the archive only if needed."""
    target_dir.mkdir(parents=True, exist_ok=True)
    archive = target_dir / ARCHIVE
    if not archive.exists():
        partial = archive.with_suffix(".part")
        with urllib.request.urlopen(url, timeout=60) as resp, partial.open("wb") as out:
            shutil.copyfileobj(resp, out)
        partial.replace(archive)
    verify(archive, expected)

    with zipfile.ZipFile(archive) as z:
        for name in z.namelist():
            if not (target_dir / name).exists():
                z.extract(name, target_dir)
    return target_dir


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Download and verify the Olist dataset.")
    p.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    args = p.parse_args(argv)
    print(fetch(args.dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
