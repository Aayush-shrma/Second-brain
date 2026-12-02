"""End-to-end checks on a throwaway index. Run: pytest -q"""

import os
import time
from pathlib import Path

import pytest

os.environ["SB_EMBEDDINGS"] = os.environ.get("SB_TEST_EMBEDDINGS", "false")


@pytest.fixture()
def brain(tmp_path, monkeypatch):
    from app import config

    monkeypatch.setattr(config.settings, "data_dir", tmp_path / "data")
    config.settings.data_dir.mkdir()
    from app import db, embed

    db._local.conn = None
    db.init()
    embed.index.mark_dirty()
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "rent-agreement.md").write_text(
        "Lease for flat 4B. Monthly rent is 18,000 rupees, due on the 5th. Deposit: two months.", encoding="utf-8")
    (docs / "dsa-notes.txt").write_text(
        "Dijkstra finds shortest paths with a priority queue. Complexity O((V+E) log V).", encoding="utf-8")
    (docs / "node_modules").mkdir()
    (docs / "node_modules" / "junk.js").write_text("rent rent rent", encoding="utf-8")
    with db.write() as w:
        w.execute("INSERT INTO sources (path) VALUES (?)", (str(docs),))
    yield docs
    db.conn().close()
    db._local.conn = None


def _index_all(docs: Path):
    from app import indexer

    for p in docs.rglob("*"):
        if p.is_file():
            indexer.index_file(p)


def test_index_and_keyword_search(brain):
    from app.search import search

    _index_all(brain)
    res = search("rent deposit")
    assert res and res[0]["name"] == "rent-agreement.md"
    assert "<mark>" in res[0]["snippet"]
    assert all("node_modules" not in r["path"] for r in res)


def test_search_by_filename(brain):
    from app.search import search

    _index_all(brain)
    assert search("dsa")[0]["name"] == "dsa-notes.txt"


def test_reindex_after_edit_and_delete(brain):
    from app import indexer
    from app.search import search

    _index_all(brain)
    f = brain / "dsa-notes.txt"
    time.sleep(0.01)
    f.write_text("Bellman-Ford handles negative edges.", encoding="utf-8")
    os.utime(f, (time.time() + 5, time.time() + 5))
    assert indexer.index_file(f) == "indexed"
    assert not search("dijkstra")
    assert search("bellman")[0]["name"] == "dsa-notes.txt"

    f.unlink()
    indexer.remove_path(f)
    assert not search("bellman")


def test_unchanged_file_is_skipped(brain):
    from app import indexer

    _index_all(brain)
    assert indexer.index_file(brain / "rent-agreement.md") == "skipped"


@pytest.mark.skipif(os.environ["SB_EMBEDDINGS"] != "true", reason="set SB_TEST_EMBEDDINGS=true")
def test_search_by_meaning(brain):
    from app.search import search

    _index_all(brain)
    res = search("how much do I pay for my apartment each month")
    assert res[0]["name"] == "rent-agreement.md"
    assert "meaning" in res[0]["matched_by"]
    assert search("graph algorithm for the fastest route")[0]["name"] == "dsa-notes.txt"


def test_chunking_keeps_overlap_and_bounds():
    from app.extract import chunk

    text = " ".join(f"word{i}." for i in range(1000))
    pieces = chunk([(1, text)], 300, 50)
    assert len(pieces) > 5
    assert all(len(t) <= 300 for _, t in pieces)
    assert all(p == 1 for p, _ in pieces)
