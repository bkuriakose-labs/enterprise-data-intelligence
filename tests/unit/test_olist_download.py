import hashlib
import zipfile

import pytest

from ingestion.olist.download import FILES, ChecksumError, fetch, verify


def test_verify_accepts_the_right_checksum_and_rejects_others(tmp_path):
    f = tmp_path / "a.bin"
    f.write_bytes(b"orders")
    verify(f, hashlib.sha256(b"orders").hexdigest())
    with pytest.raises(ChecksumError):
        verify(f, "0" * 64)


def test_fetch_uses_a_verified_local_archive_without_downloading(tmp_path):
    archive = tmp_path / "olist.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("olist_sellers_dataset.csv", "seller_id,seller_state\nabc,SP\n")
    expected = hashlib.sha256(archive.read_bytes()).hexdigest()

    folder = fetch(tmp_path, url="http://invalid.example/never-called", expected=expected)

    assert (folder / "olist_sellers_dataset.csv").read_text().startswith("seller_id")


def test_fetch_refuses_a_tampered_archive(tmp_path):
    (tmp_path / "olist.zip").write_bytes(b"not the dataset")
    with pytest.raises(ChecksumError):
        fetch(tmp_path, url="http://invalid.example/never-called")


def test_every_order_table_is_listed_with_a_row_count():
    assert len(FILES) == 9
    assert FILES["olist_orders_dataset.csv"] == FILES["olist_customers_dataset.csv"]
    assert all(rows > 0 for rows in FILES.values())
