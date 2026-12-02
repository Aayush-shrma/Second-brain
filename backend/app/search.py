"""Hybrid search: BM25 over FTS5 plus embedding similarity, merged with reciprocal rank fusion."""

import re
import time
from dataclasses import dataclass, field

from . import db, embed

RRF_K = 60
# bge-small cosine scores: related passages land around 0.65+, unrelated ones 0.40-0.57.
MIN_SIMILARITY = 0.6
STOP = {"the", "a", "an", "of", "to", "in", "on", "for", "and", "or", "is", "was", "my", "me", "i",
        "what", "where", "when", "which", "that", "this", "with", "about", "from", "did", "do", "it"}


@dataclass
class Hit:
    chunk_id: int
    file_id: int
    score: float
    text: str
    page: int | None
    sources: set[str] = field(default_factory=set)


def _terms(q: str) -> list[str]:
    words = re.findall(r"[\w]+", q.lower())
    return [w for w in words if w not in STOP and len(w) > 1] or words


def _fts_query(terms: list[str]) -> str:
    # prefix match on every term, any term may match; BM25 rewards documents matching more of them
    return " OR ".join(f'"{t}"*' for t in terms)


def _allowed_files(kinds: list[str] | None, since: float | None) -> set[int] | None:
    if not kinds and not since:
        return None
    sql, args = "SELECT id FROM files WHERE 1=1", []
    if kinds:
        sql += f" AND kind IN ({','.join('?' * len(kinds))})"
        args += kinds
    if since:
        sql += " AND mtime >= ?"
        args.append(since)
    return {r[0] for r in db.conn().execute(sql, args)}


def _chunks_for_files(file_ids: set[int]) -> set[int]:
    if not file_ids:
        return set()
    c = db.conn()
    ids: set[int] = set()
    fl = list(file_ids)
    for i in range(0, len(fl), 900):
        part = fl[i:i + 900]
        ids |= {r[0] for r in c.execute(f"SELECT id FROM chunks WHERE file_id IN ({','.join('?' * len(part))})", part)}
    return ids


def search_chunks(q: str, k: int = 30, kinds: list[str] | None = None, days: int | None = None) -> list[Hit]:
    c = db.conn()
    since = time.time() - days * 86400 if days else None
    allowed_files = _allowed_files(kinds, since)
    if allowed_files is not None and not allowed_files:
        return []

    ranks: dict[int, float] = {}
    via: dict[int, set[str]] = {}

    terms = _terms(q)
    if terms:
        rows = c.execute(
            "SELECT rowid FROM chunks_fts WHERE chunks_fts MATCH ? ORDER BY bm25(chunks_fts, 1.0, 4.0) LIMIT 200",
            (_fts_query(terms),),
        ).fetchall()
        rank = 0
        allowed_chunks = _chunks_for_files(allowed_files) if allowed_files is not None else None
        for (cid,) in rows:
            if allowed_chunks is not None and cid not in allowed_chunks:
                continue
            ranks[cid] = ranks.get(cid, 0) + 1 / (RRF_K + rank)
            via.setdefault(cid, set()).add("keyword")
            rank += 1
            if rank >= 100:
                break

    qv = embed.embed_query(q)
    if qv is not None:
        allowed_chunks = _chunks_for_files(allowed_files) if allowed_files is not None else None
        for rank, (cid, sim) in enumerate(embed.index.search(qv, 100, allowed_chunks)):
            if sim < MIN_SIMILARITY:
                break
            ranks[cid] = ranks.get(cid, 0) + 1 / (RRF_K + rank)
            via.setdefault(cid, set()).add("meaning")

    if not ranks:
        return []
    top = sorted(ranks.items(), key=lambda kv: -kv[1])[: k * 4]
    ids = [cid for cid, _ in top]
    rows = {r["id"]: r for r in c.execute(
        f"SELECT id, file_id, page, text FROM chunks WHERE id IN ({','.join('?' * len(ids))})", ids)}
    return [Hit(cid, rows[cid]["file_id"], s, rows[cid]["text"], rows[cid]["page"], via[cid])
            for cid, s in top if cid in rows]


def snippet(text: str, terms: list[str], width: int = 240) -> str:
    """Pick the window of text with the most query terms and mark them with <mark>."""
    low = text.lower()
    best, best_score = 0, -1
    positions = [m.start() for t in terms for m in re.finditer(re.escape(t), low)]
    for p in positions or [0]:
        start = max(0, p - width // 3)
        score = sum(1 for q in positions if start <= q < start + width)
        if score > best_score:
            best, best_score = start, score
    out = text[best:best + width]
    out = re.sub(r"\s+", " ", out).strip()
    if best > 0:
        out = "…" + out
    if best + width < len(text):
        out += "…"
    out = out.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    if terms:
        pat = re.compile(r"\b(" + "|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True)) + r")\w*", re.I)
        out = pat.sub(lambda m: f"<mark>{m.group(0)}</mark>", out)
    return out


def file_row(file_id: int):
    return db.conn().execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()


def search(q: str, limit: int = 20, kinds: list[str] | None = None, days: int | None = None) -> list[dict]:
    """One result per file: the best matching chunk is the snippet."""
    hits = search_chunks(q, k=limit * 3, kinds=kinds, days=days)
    terms = _terms(q)
    by_file: dict[int, dict] = {}
    for h in hits:
        if h.file_id in by_file:
            entry = by_file[h.file_id]
            entry["score"] += h.score * 0.25  # several matching chunks nudge a file up
            entry["matched_by"] = sorted(set(entry["matched_by"]) | h.sources)
            continue
        f = file_row(h.file_id)
        if f is None:
            continue
        by_file[h.file_id] = {
            "file_id": f["id"], "name": f["name"], "path": f["path"], "kind": f["kind"], "ext": f["ext"],
            "size": f["size"], "mtime": f["mtime"], "page": h.page, "snippet": snippet(h.text, terms),
            "score": h.score, "matched_by": sorted(h.sources),
        }
    # filename match is a strong signal people expect from search
    for entry in by_file.values():
        name = entry["name"].lower()
        if terms and all(t in name for t in terms):
            entry["score"] += 0.02
    results = sorted(by_file.values(), key=lambda e: -e["score"])[:limit]
    return results
