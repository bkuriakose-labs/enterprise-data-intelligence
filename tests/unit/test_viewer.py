"""The trace viewer builds from the recordings alone and escapes what it shows."""

from __future__ import annotations

from pathlib import Path

from viewer.build import build, fmt, table


def test_builds_a_page_per_question(tmp_path: Path) -> None:
    out = tmp_path / "site"
    assert build(out) == 100
    assert (out / "index.html").exists() and (out / "style.css").exists()
    assert len(list((out / "q").glob("E*.html"))) == 100
    page = (out / "q" / "E001.html").read_text(encoding="utf-8")
    assert "How many orders were placed in total?" in page
    assert "Governed" in page and "Baseline" in page and "select count(*)" in page.lower()


def test_values_are_escaped_and_formatted() -> None:
    assert fmt("<script>") == "&lt;script&gt;"
    assert fmt(99441.0) == "99,441" and fmt(None).endswith("empty</span>")
    assert fmt(4.289980432268967) == "4.29"
    assert "No rows" in table(["a"], [])


def test_home_link_and_strict_policy(tmp_path: Path) -> None:
    build(tmp_path, home="https://bkuriakose.dev/")
    index = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'href="https://bkuriakose.dev/">Back to bkuriakose.dev</a>' in index
    assert "default-src 'none'" in index and "<script" not in index
