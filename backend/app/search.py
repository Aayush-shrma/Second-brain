"""Hybrid search: BM25 over FTS5 plus embedding similarity, merged with reciprocal rank fusion."""

import re
import time
from dataclasses import dataclass, field

from . import dates, db, embed, vision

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


# How people type vs how documents say it. Matched as whole words, never as prefixes.
SYNONYMS = {
    "sem": ["semester"], "semester": ["sem"],
    "result": ["marksheet", "grade", "sgpa", "cgpa", "transcript"], "marks": ["marksheet", "grade", "sgpa"],
    "pic": ["photo", "image"], "pics": ["photo", "image"], "ss": ["screenshot"],
    "cv": ["resume"], "resume": ["cv"],
}
ROMAN = ["i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x"]
ORDINAL = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"]
# Words that say what kind of file is wanted. They lift that kind; they are not a hard filter.
KIND_HINTS = {
    "photo": "image", "photos": "image", "pic": "image", "pics": "image", "picture": "image", "pictures": "image",
    "image": "image", "images": "image", "screenshot": "image", "screenshots": "image", "selfie": "image",
    "pdf": "pdf", "pdfs": "pdf",
}


# Words that say "show me things" without saying which: with a time or kind, they mean browse.
FILLER = {"files", "file", "stuff", "things", "everything", "all", "anything", "ones", "taken", "saved", "made",
          "show", "find", "get", "some", "any", "every", "were", "i", "took", "had"}


def _terms(q: str) -> list[str]:
    words = re.findall(r"[\w]+", q.lower())
    return [w for w in words if w not in STOP and (len(w) > 1 or w.isdigit())] or words


def _expand(terms: list[str]) -> list[str]:
    """Extra whole-word forms: sem -> semester, 5 -> v / fifth / 5th, result -> marksheet."""
    out: list[str] = []
    for t in terms:
        out += SYNONYMS.get(t, [])
        if t.isdigit() and 1 <= int(t) <= 10:
            out += [ROMAN[int(t) - 1], ORDINAL[int(t) - 1], t + ("st" if t == "1" else "nd" if t == "2" else "rd" if t == "3" else "th")]
    return [w for w in dict.fromkeys(out) if w not in terms]


def kind_hint(q: str) -> str | None:
    return next((KIND_HINTS[w] for w in re.findall(r"\w+", q.lower()) if w in KIND_HINTS), None)


def _fts_query(terms: list[str]) -> str:
    # prefix match on every typed term, whole-word match on expansions; any may match and
    # BM25 rewards chunks matching more of them. Bare digits are whole-word too ("5"* would hit "500").
    typed = [f'"{t}"' if t.isdigit() else f'"{t}"*' for t in terms]
    return " OR ".join(typed + [f'"{t}"' for t in _expand(terms)])


def _where(kinds: list[str] | None, since: float | None, until: float | None) -> tuple[str, list]:
    sql, args = "", []
    if kinds:
        sql += f" AND kind IN ({','.join('?' * len(kinds))})"
        args += kinds
    if since:
        sql += " AND mtime >= ?"
        args.append(since)
    if until:
        sql += " AND mtime < ?"
        args.append(until)
    return sql, args


def _allowed_files(kinds: list[str] | None, since: float | None, until: float | None = None,
                   only: set[int] | None = None) -> set[int] | None:
    if not kinds and not since and not until:
        return only
    where, args = _where(kinds, since, until)
    ids = {r[0] for r in db.conn().execute("SELECT id FROM files WHERE 1=1" + where, args)}
    return ids if only is None else ids & only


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


def search_chunks(q: str, k: int = 30, kinds: list[str] | None = None, days: int | None = None,
                  since: float | None = None, until: float | None = None, only: set[int] | None = None) -> list[Hit]:
    c = db.conn()
    if days:
        since = max(since or 0, time.time() - days * 86400)
    allowed_files = _allowed_files(kinds, since, until, only)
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

    # pictures that look like the query; a picture counts through its file's first chunk
    looks = vision.search(q, 50, allowed_files)
    if looks:
        first = {r[0]: r[1] for r in c.execute(
            f"SELECT file_id, MIN(id) FROM chunks WHERE file_id IN ({','.join('?' * len(looks))}) GROUP BY file_id",
            [fid for fid, _ in looks])}
        for rank, (fid, _) in enumerate(looks):
            if fid in first:
                cid = first[fid]
                ranks[cid] = ranks.get(cid, 0) + 1 / (RRF_K + rank)
                via.setdefault(cid, set()).add("looks")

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


def understand(q: str) -> dict:
    """What the search read out of the query, shown to the user as chips."""
    rest, when = dates.parse(q)
    return {"query": rest, "when": when.label if when else None, "kind": kind_hint(q)}


def _row(f, **extra) -> dict:
    return {"file_id": f["id"], "name": f["name"], "path": f["path"], "kind": f["kind"], "ext": f["ext"],
            "size": f["size"], "mtime": f["mtime"], "page": None, "snippet": "", "score": 0.0,
            "matched_by": []} | extra


def _browse(limit: int, kinds, since, until, only: set[int] | None) -> list[dict]:
    """No words to match, only filters ("screenshots from last week"): newest first."""
    where, args = _where(kinds, since, until)
    sql = "SELECT * FROM files WHERE status != 'error'" + where
    if only is not None:
        if not only:
            return []
        ids = list(only)[:5000]
        sql += f" AND id IN ({','.join('?' * len(ids))})"
        args += ids
    return [_row(f) for f in db.conn().execute(sql + " ORDER BY mtime DESC LIMIT ?", [*args, limit])]


def search(q: str, limit: int = 20, kinds: list[str] | None = None, days: int | None = None,
           category: str | None = None) -> list[dict]:
    """One result per file: the best matching chunk is the snippet."""
    q, when = dates.parse(q)
    since = time.time() - days * 86400 if days else None
    until = None
    if when:
        since, until = max(since or 0, when.start), when.end
    only = {fid for fid, _ in vision.categories().get(category, [])} if category else None
    hint = kind_hint(q)
    terms = [t for t in _terms(q) if t not in KIND_HINTS and t not in FILLER]
    if not terms:
        return _browse(limit, kinds or ([hint] if hint else None), since, until, only)

    hits = search_chunks(q, k=limit * 3, kinds=kinds, since=since, until=until, only=only)
    marks = terms + [t for t in _expand(terms) if len(t) > 2]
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
        by_file[h.file_id] = _row(f, page=h.page, snippet=snippet(h.text, marks), score=h.score,
                                  matched_by=sorted(h.sources))
    # filename match is a strong signal people expect from search
    for entry in by_file.values():
        name = entry["name"].lower()
        if terms and all(t in name for t in terms):
            entry["score"] += 0.02
        if hint and entry["kind"] == hint:
            entry["score"] *= 1.6
    results = by_file.values()
    if any("looks" in e["matched_by"] for e in results):
        # when pictures match by sight, a picture whose OCR text only vaguely relates is noise
        results = [e for e in results if not (e["kind"] == "image" and e["matched_by"] == ["meaning"])]
    return sorted(results, key=lambda e: -e["score"])[:limit]


def by_picture(v, limit: int = 40, exclude: int | None = None) -> list[dict]:
    """Pictures that look like the given CLIP vector (an uploaded image or another file)."""
    out = []
    for fid, s in vision.similar_to(v, limit, exclude, floor=0.6):
        f = file_row(fid)
        if f is not None:
            out.append(_row(f, score=round(s, 3), matched_by=["looks"]))
    return out
