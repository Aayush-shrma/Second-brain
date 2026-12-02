"""HTTP API. Run with: uvicorn app.main:app --port 8765"""

import asyncio
import json
import logging
import os
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import ask, db, embed, indexer
from .search import file_row, search

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init()
    indexer.start()
    # warm the embedding model in the background so the first search is fast
    asyncio.get_running_loop().run_in_executor(None, embed.model)
    yield
    indexer.watcher.stop()


app = FastAPI(title="Second Brain", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])


# ---------- status ----------

@app.get("/api/status")
async def status():
    c = db.conn()
    counts = {r["kind"]: r["n"] for r in c.execute("SELECT kind, COUNT(*) n FROM files GROUP BY kind")}
    problems = c.execute("SELECT COUNT(*) FROM files WHERE status = 'error'").fetchone()[0]
    return {
        "files": sum(counts.values()), "by_kind": counts, "errors": problems,
        "chunks": c.execute("SELECT COUNT(*) FROM chunks").fetchone()[0],
        "indexer": indexer.progress.snapshot(),
        "embeddings": embed.status(),
        "llm": await ask.provider(),
    }


@app.get("/api/events")
async def events(request: Request):
    """Server-sent events with indexer progress, pushed whenever it changes."""
    async def stream():
        last = -1
        while not await request.is_disconnected():
            snap = indexer.progress.snapshot()
            if snap["version"] != last:
                last = snap["version"]
                yield f"data: {json.dumps(snap)}\n\n"
            await asyncio.sleep(0.4)
    return StreamingResponse(stream(), media_type="text/event-stream")


# ---------- AI key ----------

class KeyIn(BaseModel):
    key: str


@app.post("/api/llm/key")
async def set_key(body: KeyIn):
    """Check the key with its provider and save it to backend/.env. The key is never sent back."""
    try:
        return await ask.connect_key(body.key)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(502, f"Could not reach the provider: {e}")


@app.delete("/api/llm/key")
def clear_key():
    ask.disconnect()
    return {"ok": True}


# ---------- sources ----------

class SourceIn(BaseModel):
    path: str


@app.get("/api/sources")
def list_sources():
    rows = db.conn().execute(
        "SELECT s.id, s.path, COUNT(f.id) files, COALESCE(SUM(f.size), 0) bytes, "
        "SUM(CASE WHEN f.status = 'error' THEN 1 ELSE 0 END) errors "
        "FROM sources s LEFT JOIN files f ON f.source_id = s.id GROUP BY s.id ORDER BY s.path").fetchall()
    return [dict(r) | {"exists": Path(r["path"]).is_dir()} for r in rows]


@app.get("/api/sources/suggestions")
def suggestions():
    home = Path.home()
    picks = [home / n for n in ("Documents", "Desktop", "Downloads", "Pictures/Screenshots", "OneDrive/Documents")]
    taken = {r[0] for r in db.conn().execute("SELECT path FROM sources")}
    return [str(p) for p in picks if p.is_dir() and str(p) not in taken]


@app.post("/api/sources")
def add_source(body: SourceIn):
    p = Path(os.path.expandvars(os.path.expanduser(body.path.strip().strip('"')))).resolve()
    if not p.is_dir():
        raise HTTPException(400, f"Not a folder: {p}")
    existing = [Path(r[0]) for r in db.conn().execute("SELECT path FROM sources")]
    for e in existing:
        if p == e or e in p.parents:
            raise HTTPException(409, f"Already covered by {e}")
    with db.write() as w:
        # a new parent folder absorbs any child sources (their files are kept and re-homed)
        cur = w.execute("INSERT INTO sources (path) VALUES (?)", (str(p),))
        for e in existing:
            if p in e.parents:
                w.execute("UPDATE files SET source_id = ? WHERE source_id = (SELECT id FROM sources WHERE path = ?)",
                          (cur.lastrowid, str(e)))
                w.execute("DELETE FROM sources WHERE path = ?", (str(e),))
                indexer.watcher.remove(str(e))
    indexer.watcher.add(str(p))
    indexer.enqueue("scan", str(p))
    return {"id": cur.lastrowid, "path": str(p)}


@app.delete("/api/sources/{source_id}")
def remove_source(source_id: int):
    row = db.conn().execute("SELECT path FROM sources WHERE id = ?", (source_id,)).fetchone()
    if row is None:
        raise HTTPException(404)
    indexer.watcher.remove(row["path"])
    with db.write() as w:
        for (fid,) in w.execute("SELECT id FROM files WHERE source_id = ?", (source_id,)).fetchall():
            db.delete_file(w, fid)
        w.execute("DELETE FROM sources WHERE id = ?", (source_id,))
    embed.index.mark_dirty()
    return {"ok": True}


@app.post("/api/sources/{source_id}/rescan")
def rescan(source_id: int):
    row = db.conn().execute("SELECT path FROM sources WHERE id = ?", (source_id,)).fetchone()
    if row is None:
        raise HTTPException(404)
    indexer.enqueue("scan", row["path"])
    return {"ok": True}


# ---------- search & ask ----------

@app.get("/api/search")
def do_search(q: str = Query(min_length=1, max_length=500), kind: list[str] = Query(default=[]),
              days: int | None = None, limit: int = 20):
    return {"q": q, "results": search(q, limit=min(limit, 50), kinds=kind or None, days=days)}


class AskIn(BaseModel):
    question: str


@app.post("/api/ask")
async def do_ask(body: AskIn):
    if not body.question.strip():
        raise HTTPException(400, "Empty question")

    async def stream():
        async for ev in ask.answer(body.question.strip()):
            yield f"data: {json.dumps(ev)}\n\n"
    return StreamingResponse(stream(), media_type="text/event-stream")


# ---------- files ----------

@app.get("/api/files/recent")
def recent(limit: int = 12):
    rows = db.conn().execute(
        "SELECT id file_id, name, path, kind, ext, size, mtime FROM files WHERE status != 'error' "
        "ORDER BY mtime DESC LIMIT ?", (min(limit, 50),)).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/files/problems")
def problems():
    rows = db.conn().execute(
        "SELECT id file_id, name, path, error FROM files WHERE status = 'error' ORDER BY name LIMIT 200").fetchall()
    return [dict(r) for r in rows]


@app.get("/api/files/{file_id}")
def file_detail(file_id: int):
    f = file_row(file_id)
    if f is None:
        raise HTTPException(404)
    chunks = db.conn().execute("SELECT page, text FROM chunks WHERE file_id = ? ORDER BY ord", (file_id,)).fetchall()
    text, last_page = [], None
    for c in chunks:
        if c["page"] and c["page"] != last_page:
            text.append(f"\n— page {c['page']} —\n")
            last_page = c["page"]
        text.append(c["text"])
    return dict(f) | {"text": "\n\n".join(text)[:60000]}


@app.get("/api/files/{file_id}/similar")
def similar(file_id: int, limit: int = 6):
    import numpy as np

    rows = db.conn().execute("SELECT embedding FROM chunks WHERE file_id = ? AND embedding IS NOT NULL",
                             (file_id,)).fetchall()
    if not rows:
        return []
    v = np.mean([np.frombuffer(r[0], dtype=np.float32) for r in rows], axis=0)
    v = v / (np.linalg.norm(v) or 1)
    seen, out = {file_id}, []
    for cid, score in embed.index.search(v.astype(np.float32), 200):
        if score < 0.65:  # unrelated files still score ~0.45-0.55 with bge-small
            break
        fid = db.conn().execute("SELECT file_id FROM chunks WHERE id = ?", (cid,)).fetchone()
        if fid is None or fid[0] in seen:
            continue
        seen.add(fid[0])
        f = file_row(fid[0])
        out.append({"file_id": f["id"], "name": f["name"], "path": f["path"], "kind": f["kind"],
                    "score": round(score, 3)})
        if len(out) >= limit:
            break
    return out


@app.get("/api/files/{file_id}/raw")
def raw(file_id: int):
    """Serve the file itself, for image and PDF previews. Only files that are in the index."""
    f = file_row(file_id)
    if f is None or not Path(f["path"]).is_file():
        raise HTTPException(404)
    return FileResponse(f["path"])


@app.post("/api/files/{file_id}/open")
def open_file(file_id: int, reveal: bool = False):
    f = file_row(file_id)
    if f is None or not Path(f["path"]).exists():
        raise HTTPException(404, "File is gone")
    path = f["path"]
    if sys.platform == "win32":
        if reveal:
            subprocess.Popen(["explorer", "/select,", path])
        else:
            os.startfile(path)  # noqa: S606 - opening a file the user indexed, with its default app
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", path] if reveal else ["open", path])
    else:
        subprocess.Popen(["xdg-open", str(Path(path).parent) if reveal else path])
    return {"ok": True}


# ---------- frontend (production build) ----------

if FRONTEND.is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        candidate = FRONTEND / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(FRONTEND / "index.html")
