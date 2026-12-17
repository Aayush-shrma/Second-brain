"""End-to-end checks on a throwaway index. Run: pytest -q"""

import os
import time
from pathlib import Path

import pytest

os.environ["SB_EMBEDDINGS"] = os.environ.get("SB_TEST_EMBEDDINGS", "false")
os.environ["SB_VISUAL"] = os.environ["SB_EMBEDDINGS"]


@pytest.fixture()
def brain(tmp_path, monkeypatch):
    from app import config

    monkeypatch.setattr(config.settings, "data_dir", tmp_path / "data")
    config.settings.data_dir.mkdir()
    from app import db, embed

    db._local.conn = None
    db.init()
    embed.mark_dirty()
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


def test_sem_5_finds_semester_v_marksheet(brain):
    from app.search import search

    (brain / "marksheet.txt").write_text("Statement of grades. SEMESTER - V. SGPA 8.4", encoding="utf-8")
    (brain / "prices.txt").write_text("Item costs 500 rupees", encoding="utf-8")
    _index_all(brain)
    names = [r["name"] for r in search("sem 5 results")]
    assert names[0] == "marksheet.txt"
    assert "prices.txt" not in names  # "5" must not prefix-match "500"


def test_kind_hint_lifts_pdfs():
    from app.search import kind_hint

    assert kind_hint("pdf of my sem 5 results") == "pdf"
    assert kind_hint("photo of minecraft") == "image"
    assert kind_hint("rent deposit") is None


def test_scanned_pdf_page_is_ocrd(tmp_path):
    pytest.importorskip("pypdfium2")
    from PIL import Image, ImageDraw, ImageFont

    from app.extract import extract

    img = Image.new("RGB", (1200, 400), "white")
    ImageDraw.Draw(img).text((60, 150), "SEMESTER FIVE RESULT", fill="black", font=ImageFont.load_default(size=72))
    pdf = tmp_path / "scan.pdf"
    img.save(pdf)  # an image-only PDF, like a phone scan
    pages = extract(pdf)
    assert pages and pages[0][0] == 1 and "SEMESTER" in pages[0][1].upper()


def test_dates_are_read_from_the_query():
    from datetime import date

    from app.dates import parse

    today = date(2026, 12, 17)
    rest, when = parse("screenshots from last week", today)
    assert rest == "screenshots" and when.label == "last week"
    assert parse("photos in march", today)[1].label == "March 2026"
    assert parse("may i see my resume", today)[1] is None


def test_query_with_only_a_time_lists_recent_files(brain):
    from app.search import search

    _index_all(brain)
    names = {r["name"] for r in search("files from this year")}
    assert {"rent-agreement.md", "dsa-notes.txt"} <= names


def test_duplicates_need_matching_pixels(brain, monkeypatch):
    """CLIP says all three look alike; only the true copy shares pixels with the original."""
    import numpy as np
    from PIL import Image, ImageDraw

    from app import db, vision

    def picture(name, shape):
        im = Image.new("RGB", (200, 120), "white")
        d = ImageDraw.Draw(im)
        d.rectangle((10, 10, 90, 110), fill="black") if shape == "left" else d.rectangle((110, 10, 190, 110), fill="black")
        im.save(brain / name)

    picture("a.png", "left")
    picture("a-copy.png", "left")
    picture("b.png", "right")
    v = np.ones(512, dtype=np.float32) / np.sqrt(512)
    with db.write() as w:
        for name in ("a.png", "a-copy.png", "b.png"):
            cur = w.execute("INSERT INTO files (source_id, path, name, ext, kind, size, mtime) VALUES (1,?,?,'.png','image',1,1)",
                            (str(brain / name), name))
            w.execute("INSERT INTO visuals (file_id, embedding) VALUES (?,?)", (cur.lastrowid, v.tobytes()))
    vision.index.mark_dirty()
    groups = vision.duplicates()
    names = [{db.conn().execute("SELECT name FROM files WHERE id=?", (i,)).fetchone()[0] for i in g} for g in groups]
    assert names == [{"a.png", "a-copy.png"}]


def test_file_detail_has_file_id(brain):
    from app.main import file_detail
    from app.search import search

    _index_all(brain)
    fid = search("rent")[0]["file_id"]
    assert file_detail(fid)["file_id"] == fid  # the preview builds image URLs from it
