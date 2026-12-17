"""SQLite storage: files, chunks (with embeddings) and an FTS5 index over the chunks."""

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .config import settings

SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS sources (
    id    INTEGER PRIMARY KEY,
    path  TEXT NOT NULL UNIQUE,
    added REAL NOT NULL DEFAULT (unixepoch('subsec'))
);

CREATE TABLE IF NOT EXISTS files (
    id         INTEGER PRIMARY KEY,
    source_id  INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    path       TEXT NOT NULL UNIQUE,
    name       TEXT NOT NULL,
    ext        TEXT NOT NULL,
    kind       TEXT NOT NULL,          -- doc | pdf | image | code | data
    size       INTEGER NOT NULL,
    mtime      REAL NOT NULL,
    indexed_at REAL,
    status     TEXT NOT NULL DEFAULT 'ok',  -- ok | empty | error
    error      TEXT
);
CREATE INDEX IF NOT EXISTS files_source ON files(source_id);
CREATE INDEX IF NOT EXISTS files_mtime ON files(mtime);

CREATE TABLE IF NOT EXISTS chunks (
    id        INTEGER PRIMARY KEY,
    file_id   INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    ord       INTEGER NOT NULL,
    page      INTEGER,
    text      TEXT NOT NULL,
    embedding BLOB
);
CREATE INDEX IF NOT EXISTS chunks_file ON chunks(file_id);

-- one CLIP vector per image, for searching photos by what they show
CREATE TABLE IF NOT EXISTS visuals (
    file_id   INTEGER PRIMARY KEY REFERENCES files(id) ON DELETE CASCADE,
    embedding BLOB NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    text, name, content='', contentless_delete=1, tokenize='porter unicode61 remove_diacritics 2'
);
"""

_local = threading.local()
_write_lock = threading.Lock()


def _connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def conn() -> sqlite3.Connection:
    """One connection per thread."""
    c = getattr(_local, "conn", None)
    if c is None:
        c = _connect(settings.db_path)
        _local.conn = c
    return c


@contextmanager
def write() -> Iterator[sqlite3.Connection]:
    """Serialize writers and commit (or roll back) as one transaction."""
    c = conn()
    with _write_lock:
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise


def init() -> None:
    c = conn()
    c.executescript(SCHEMA)
    c.commit()


def delete_file_chunks(c: sqlite3.Connection, file_id: int) -> None:
    ids = [r[0] for r in c.execute("SELECT id FROM chunks WHERE file_id = ?", (file_id,))]
    c.executemany("DELETE FROM chunks_fts WHERE rowid = ?", [(i,) for i in ids])
    c.execute("DELETE FROM chunks WHERE file_id = ?", (file_id,))


def delete_file(c: sqlite3.Connection, file_id: int) -> None:
    delete_file_chunks(c, file_id)
    c.execute("DELETE FROM files WHERE id = ?", (file_id,))
