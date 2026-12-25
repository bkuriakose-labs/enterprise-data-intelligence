"""One test database for every integration test: sample loaded, roles created, dbt built.

It is dropped and recreated each run, so the full data in the main database is never touched.
"""

import os
from pathlib import Path

import psycopg
import pytest

from ingestion.olist.load import DSN, load
from security.apply import apply

ROOT = Path(__file__).resolve().parents[2]
TEST_DB = "edi_test"
TEST_DSN = DSN.rsplit("/", 1)[0] + f"/{TEST_DB}"


@pytest.fixture(scope="session")
def warehouse():
    if os.environ.get("EDI_STACK") != "1":
        pytest.skip("needs EDI_STACK=1")
    with psycopg.connect(DSN, autocommit=True) as admin:
        admin.execute(f"drop database if exists {TEST_DB} with (force)")
        admin.execute(f"create database {TEST_DB}")
    load(TEST_DSN, ROOT / "sample-data/olist")
    apply(TEST_DSN)

    from dbt.cli.main import dbtRunner

    os.environ["EDI_PG_DB"] = TEST_DB
    try:
        project = str(ROOT / "warehouse")
        result = dbtRunner().invoke(
            ["build", "--project-dir", project, "--profiles-dir", project, "--quiet"]
        )
    finally:
        del os.environ["EDI_PG_DB"]
    assert result.success, result.exception
    with psycopg.connect(TEST_DSN, autocommit=True) as conn:
        yield conn
