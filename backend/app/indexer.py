"""Background indexing: one worker thread drains a queue of paths; watchdog keeps it fed."""

import logging
import os
import queue
import threading
import time
from pathlib import Path

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from . import db, embed
from .config import settings
from .extract import SUPPORTED, chunk, extract, kind_of, should_skip

log = logging.getLogger(__name__)


class Progress:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.state = "idle"  # idle | scanning | indexing
        self.queued = 0
        self.done = 0
        self.current: str | None = None
        self.last_error: str | None = None
        self.version = 0  # bumps on every change so clients can poll cheaply
        self.cond = threading.Condition(self.lock)

    def update(self, **kw) -> None:
        with self.cond:
            for k, v in kw.items():
                setattr(self, k, v)
            self.version += 1
            self.cond.notify_all()

    def snapshot(self) -> dict:
        with self.lock:
            return {"state": self.state, "queued": self.queued, "done": self.done,
                    "current": self.current, "last_error": self.last_error, "version": self.version}


progress = Progress()
_queue: "queue.Queue[tuple[str, str]]" = queue.Queue()  # (action, path)
_pending: set[str] = set()
_pending_lock = threading.Lock()


def _source_for(path: Path) -> tuple[int, Path] | None:
    best = None
    for row in db.conn().execute("SELECT id, path FROM sources"):
        root = Path(row["path"])
        try:
            path.relative_to(root)
        except ValueError:
            continue
        if best is None or len(str(root)) > len(str(best[1])):
            best = (row["id"], root)
    return best


def _eligible(path: Path, root: Path) -> bool:
    if path.suffix.lower() not in SUPPORTED:
        return False
    if path.name.startswith("~$"):  # Office lock files
        return False
    return not should_skip(path.relative_to(root))


def enqueue(action: str, path: str) -> None:
    key = f"{action}:{path}"
    with _pending_lock:
        if key in _pending:
            return
        _pending.add(key)
    _queue.put((action, path))
    progress.update(queued=_queue.qsize())


def index_file(path: Path) -> str:
    """Index or re-index one file. Returns 'skipped', 'indexed', 'empty' or 'error'."""
    src = _source_for(path)
    if src is None:
        return "skipped"
    source_id, root = src
    if not path.is_file() or not _eligible(path, root):
        return "skipped"
    st = path.stat()
    c = db.conn()
    row = c.execute("SELECT id, size, mtime, status FROM files WHERE path = ?", (str(path),)).fetchone()
    unchanged = row and row["size"] == st.st_size and abs(row["mtime"] - st.st_mtime) < 1e-3
    if unchanged and row["status"] != "error":  # failed files get another try on every scan
        return "skipped"

    ext = path.suffix.lower()
    meta = (source_id, str(path), path.name, ext, kind_of(ext), st.st_size, st.st_mtime)
    status, error, pieces = "ok", None, []
    if st.st_size > settings.max_file_mb * 1024 * 1024:
        status, error = "error", f"larger than {settings.max_file_mb:g} MB"
    else:
        try:
            pieces = chunk(extract(path), settings.chunk_chars, settings.chunk_overlap)
            if not pieces:
                status = "empty"
        except Exception as e:
            status, error = "error", f"{type(e).__name__}: {e}"[:300]
            log.info("Could not read %s: %s", path, error)

    # embed before taking the write lock: it is the slow part
    vectors = embed.embed_passages([f"{path.name}\n{t}" for _, t in pieces]) if pieces else None

    with db.write() as w:
        if row:
            db.delete_file_chunks(w, row["id"])
            w.execute(
                "UPDATE files SET source_id=?, path=?, name=?, ext=?, kind=?, size=?, mtime=?, "
                "indexed_at=?, status=?, error=? WHERE id=?",
                (*meta, time.time(), status, error, row["id"]),
            )
            file_id = row["id"]
        else:
            cur = w.execute(
                "INSERT INTO files (source_id, path, name, ext, kind, size, mtime, indexed_at, status, error) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (*meta, time.time(), status, error),
            )
            file_id = cur.lastrowid
        # Every file gets at least one row in the FTS index so it can be found by name.
        if not pieces:
            pieces = [(None, "")]
        stem = path.stem.replace("_", " ").replace("-", " ")
        for i, (page, text) in enumerate(pieces):
            blob = vectors[i].tobytes() if vectors is not None and i < len(vectors) else None
            cur = w.execute(
                "INSERT INTO chunks (file_id, ord, page, text, embedding) VALUES (?,?,?,?,?)",
                (file_id, i, page, text, blob),
            )
            w.execute("INSERT INTO chunks_fts (rowid, text, name) VALUES (?,?,?)",
                      (cur.lastrowid, text, f"{path.name} {stem}"))
    embed.index.mark_dirty()
    return "indexed" if status == "ok" else status


def remove_path(path: Path) -> None:
    """Forget a file, or every file under a folder."""
    p = str(path)
    prefix = p.rstrip(os.sep) + os.sep
    with db.write() as w:
        rows = w.execute(
            "SELECT id FROM files WHERE path = ? OR substr(path, 1, ?) = ?",
            (p, len(prefix), prefix),
        ).fetchall()
        for r in rows:
            db.delete_file(w, r["id"])
    if rows:
        embed.index.mark_dirty()


def scan_source(root: Path) -> None:
    """Queue every eligible file under root and forget files that no longer exist."""
    progress.update(state="scanning", current=str(root))
    seen: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not (d in {"node_modules", ".git", ".venv", "venv", "__pycache__", "AppData"} or d.startswith("."))]
        for name in filenames:
            p = Path(dirpath) / name
            if _eligible(p, root):
                seen.add(str(p))
                enqueue("index", str(p))
    src = _source_for(root)
    if src:
        stale = [r for r in db.conn().execute("SELECT id, path FROM files WHERE source_id = ?", (src[0],))
                 if r["path"] not in seen]
        if stale:
            with db.write() as w:
                for r in stale:
                    db.delete_file(w, r["id"])
            embed.index.mark_dirty()


def _worker() -> None:
    while True:
        action, path = _queue.get()
        with _pending_lock:
            _pending.discard(f"{action}:{path}")
        try:
            progress.update(state="indexing", current=path, queued=_queue.qsize())
            if action == "index":
                index_file(Path(path))
            elif action == "remove":
                remove_path(Path(path))
            elif action == "scan":
                scan_source(Path(path))
        except Exception as e:
            log.exception("Indexer failed on %s", path)
            progress.update(last_error=f"{Path(path).name}: {e}")
        finally:
            with progress.lock:
                done = progress.done + (1 if action == "index" else 0)
            empty = _queue.empty()
            progress.update(done=done, queued=_queue.qsize(),
                            state="idle" if empty else progress.state,
                            current=None if empty else progress.current)


class _Handler(FileSystemEventHandler):
    def on_created(self, e: FileSystemEvent) -> None:
        if not e.is_directory:
            enqueue("index", e.src_path)

    def on_modified(self, e: FileSystemEvent) -> None:
        if not e.is_directory:
            enqueue("index", e.src_path)

    def on_deleted(self, e: FileSystemEvent) -> None:
        enqueue("remove", e.src_path)

    def on_moved(self, e: FileSystemEvent) -> None:
        enqueue("remove", e.src_path)
        if e.is_directory:
            enqueue("scan", e.dest_path)
        else:
            enqueue("index", e.dest_path)


class Watcher:
    def __init__(self) -> None:
        self.observer = Observer()
        self.watches: dict[str, object] = {}
        self.handler = _Handler()

    def start(self) -> None:
        self.observer.start()

    def add(self, path: str) -> None:
        if path not in self.watches and Path(path).is_dir():
            self.watches[path] = self.observer.schedule(self.handler, path, recursive=True)

    def remove(self, path: str) -> None:
        w = self.watches.pop(path, None)
        if w is not None:
            self.observer.unschedule(w)

    def stop(self) -> None:
        self.observer.stop()


watcher = Watcher()


def start() -> None:
    threading.Thread(target=_worker, name="indexer", daemon=True).start()
    watcher.start()
    for row in db.conn().execute("SELECT path FROM sources"):
        watcher.add(row["path"])
        enqueue("scan", row["path"])  # catch up on anything changed while we were off
