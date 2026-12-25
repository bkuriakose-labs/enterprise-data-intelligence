"""Create the persona roles in a database: ``python -m security.apply``.

Run after the load and before ``dbt build``, which grants each role its tables and columns.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import psycopg

from ingestion.olist.load import DSN

ROLE_PASSWORD = os.environ.get("EDI_ROLE_PASSWORD", "edi-local-only")
PERSONAS = ("edi_analyst", "edi_finance", "edi_regional_sp")


def apply(dsn: str, password: str = ROLE_PASSWORD) -> None:
    script = (Path(__file__).parent / "roles.sql").read_text(encoding="utf-8")
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("select set_config('edi.role_password', %s, false)", (password,))
        conn.execute(script)


def persona_dsn(dsn: str, persona: str, password: str = ROLE_PASSWORD) -> str:
    """The same database, logged in as a persona."""
    scheme, rest = dsn.split("://", 1)
    return f"{scheme}://{persona}:{password}@{rest.split('@', 1)[1]}"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Create the persona roles.")
    p.add_argument("--dsn", default=DSN)
    apply(p.parse_args(argv).dsn)
    print("roles:", ", ".join(PERSONAS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
