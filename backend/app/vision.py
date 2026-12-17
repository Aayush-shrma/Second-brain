"""Search photos by what they show. CLIP puts images and text in one vector space, so
"me eating pizza" or "minecraft" finds the picture itself, even when it has no text to OCR."""

import logging
import os
import threading
from pathlib import Path

import numpy as np

from . import db
from .config import settings
from .embed import VectorIndex, _normalize

log = logging.getLogger(__name__)

# CLIP ViT-B/32 text-to-image cosine, measured on 200 real screenshots: a true match ("minecraft")
# scores 0.26-0.30, while the best picture for something absent ("a map") tops out near 0.236.
MIN_SIMILARITY = 0.25
# Only keep pictures close to the best one: scores are compressed, so a wide gap returns noise.
MAX_GAP = 0.03

_models: dict = {}
_lock = threading.Lock()
_error: str | None = None


def _load(name: str, cls_name: str):
    """Load a CLIP half once. Returns None if visual search is off or the model failed to load."""
    global _error
    if not settings.visual or _error:
        return None
    if name not in _models:
        with _lock:
            if name not in _models:
                try:
                    import fastembed

                    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
                    _models[name] = getattr(fastembed, cls_name)(name, cache_dir=str(settings.data_dir / "models"))
                except Exception as e:  # no network on first run, etc.
                    _error = str(e)
                    log.warning("Visual search disabled: %s", e)
                    return None
    return _models[name]


def status() -> dict:
    return {"enabled": settings.visual, "loaded": settings.clip_image_model in _models, "error": _error}


def embed_image(path: Path) -> np.ndarray | None:
    m = _load(settings.clip_image_model, "ImageEmbedding")
    if m is None:
        return None
    return _normalize(np.array(list(m.embed([str(path)]))))[0]


def embed_text(text: str) -> np.ndarray | None:
    m = _load(settings.clip_text_model, "TextEmbedding")
    if m is None:
        return None
    return _normalize(np.array(list(m.embed([text]))))[0]


def thumbnail(file_id: int, path: Path, mtime: float) -> Path:
    """Small cached JPEG for grids, so a page of 60 screenshots does not pull 60 full PNGs."""
    out = settings.data_dir / "thumbs" / f"{file_id}-{int(mtime)}.jpg"
    if not out.exists():
        from PIL import Image

        out.parent.mkdir(exist_ok=True)
        tmp = out.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
        with Image.open(path) as im:
            im = im.convert("RGB")
            im.thumbnail((480, 480))
            im.save(tmp, "JPEG", quality=82)
        os.replace(tmp, out)  # two grids asking at once must not see a half-written file
    return out


def has(file_id: int) -> bool:
    return db.conn().execute("SELECT 1 FROM visuals WHERE file_id = ?", (file_id,)).fetchone() is not None


def store(file_id: int, path: Path) -> bool:
    """Embed one image and save its vector. A picture CLIP cannot read is skipped, not fatal."""
    try:
        v = embed_image(path)
    except Exception as e:
        log.info("No visual vector for %s: %s", path, e)
        return False
    if v is None:
        return False
    with db.write() as w:
        w.execute("INSERT OR REPLACE INTO visuals (file_id, embedding) VALUES (?, ?)", (file_id, v.tobytes()))
    index.mark_dirty()
    try:  # made now, in the background, so galleries open instantly
        thumbnail(file_id, path, path.stat().st_mtime)
    except Exception as e:
        log.info("No thumbnail for %s: %s", path, e)
    return True


def search(q: str, k: int = 50, allowed_files: set[int] | None = None) -> list[tuple[int, float]]:
    """(file_id, similarity) for pictures that look like the query, best first."""
    qv = embed_text(q)
    if qv is None:
        return []
    hits = index.search(qv, k, allowed_files)
    if not hits or hits[0][1] < MIN_SIMILARITY:
        return []
    floor = max(MIN_SIMILARITY, hits[0][1] - MAX_GAP)
    return [(fid, s) for fid, s in hits if s >= floor]


index = VectorIndex("SELECT file_id, embedding FROM visuals")


# ---------- auto categories ----------

# Zero-shot: each picture goes to the category whose prompts it matches best, if it is sure enough.
# Prompts were checked against real screenshots; faces and video stills land in "people".
CATEGORIES: list[tuple[str, str, list[str]]] = [
    ("games", "Games", ["a screenshot of a video game", "minecraft gameplay", "a video game menu"]),
    ("code", "Code & terminal", ["a screenshot of source code in a code editor", "a terminal with command line output"]),
    ("chats", "Chats", ["a screenshot of a chat conversation", "a messaging app with text bubbles"]),
    ("people", "People", ["a photo of a person", "a selfie", "a group photo of friends", "a close-up of a face"]),
    ("food", "Food", ["a photo of food", "a person eating a meal"]),
    ("web", "Websites & apps", ["a screenshot of a website", "a web browser page", "a user interface mockup",
                                "a form in a web app"]),
    ("videos", "Videos", ["a screenshot of a youtube video player", "a movie scene"]),
    ("docs", "Documents & slides", ["a screenshot of a document with paragraphs of text", "a pdf page",
                                    "a slide presentation"]),
    ("charts", "Charts & dashboards", ["a chart or graph", "a dashboard with data"]),
    ("shopping", "Shopping & receipts", ["an online shopping product page", "a receipt or a bill"]),
    ("nature", "Places & nature", ["a photo of nature and landscape", "a photo of a city street", "a photo of the sky"]),
    ("memes", "Memes", ["a meme with text over an image"]),
]
MIN_CONFIDENCE = 0.5  # below this a picture stays uncategorised rather than being filed wrongly
_cat_vecs: np.ndarray | None = None
_cat_cache: tuple[int, dict[str, list[tuple[int, float]]]] | None = None


def _category_vectors() -> np.ndarray | None:
    global _cat_vecs
    if _cat_vecs is None:
        m = _load(settings.clip_text_model, "TextEmbedding")
        if m is None:
            return None
        rows = []
        for _, _, prompts in CATEGORIES:
            v = _normalize(np.array(list(m.embed(prompts)))).mean(0)
            rows.append(v / np.linalg.norm(v))
        _cat_vecs = np.array(rows, dtype=np.float32)
    return _cat_vecs


def categories() -> dict[str, list[tuple[int, float]]]:
    """category key -> [(file_id, confidence)], most confident first. Cached until pictures change."""
    global _cat_cache
    ids, mat = index.matrix()
    if _cat_cache and _cat_cache[0] == index.version:
        return _cat_cache[1]
    P = _category_vectors()
    out: dict[str, list[tuple[int, float]]] = {k: [] for k, _, _ in CATEGORIES}
    if P is not None and len(ids):
        logits = 100 * mat @ P.T  # CLIP's own temperature
        probs = np.exp(logits - logits.max(1, keepdims=True))
        probs /= probs.sum(1, keepdims=True)
        best, conf = probs.argmax(1), probs.max(1)
        for i in np.argsort(-conf):
            if conf[i] >= MIN_CONFIDENCE:
                out[CATEGORIES[best[i]][0]].append((int(ids[i]), float(conf[i])))
    _cat_cache = (index.version, out)
    return out


# ---------- similar pictures & duplicates ----------

SIMILAR = 0.82    # top ~1% of picture pairs: same app, same game, same scene
# CLIP alone calls two different code screenshots in the same editor "duplicates" (0.95+), so CLIP
# only proposes pairs and a pixel hash of the two pictures has to agree.
DUP_CANDIDATE = 0.92
DUP_MAX_BITS = 6  # of 64 dHash bits; re-saved or slightly cropped copies differ by a few
_hash_cache: dict[tuple[int, float], int | None] = {}


def _dhash(file_id: int) -> int | None:
    r = db.conn().execute("SELECT path, mtime FROM files WHERE id = ?", (file_id,)).fetchone()
    if r is None:
        return None
    key = (file_id, r["mtime"])
    if key not in _hash_cache:
        try:
            from PIL import Image

            # the small cached thumbnail hashes the same as the original, at a fraction of the decode cost
            with Image.open(thumbnail(file_id, Path(r["path"]), r["mtime"])) as im:
                px = im.convert("L").resize((9, 8)).tobytes()
            _hash_cache[key] = sum(1 << i for i in range(64) if px[(i // 8) * 9 + i % 8] > px[(i // 8) * 9 + i % 8 + 1])
        except Exception:
            _hash_cache[key] = None
    return _hash_cache[key]


def vector_of(file_id: int) -> np.ndarray | None:
    r = db.conn().execute("SELECT embedding FROM visuals WHERE file_id = ?", (file_id,)).fetchone()
    return np.frombuffer(r[0], dtype=np.float32) if r else None


def similar_to(v: np.ndarray, k: int = 24, exclude: int | None = None, floor: float = SIMILAR) -> list[tuple[int, float]]:
    return [(fid, s) for fid, s in index.search(v, k + 1) if fid != exclude and s >= floor][:k]


def embed_upload(data: bytes) -> np.ndarray | None:
    """CLIP vector for an image someone pasted or dropped into the search box."""
    import io

    from PIL import Image

    m = _load(settings.clip_image_model, "ImageEmbedding")
    if m is None:
        return None
    img = Image.open(io.BytesIO(data)).convert("RGB")
    return _normalize(np.array(list(m.embed([img]))))[0]


_dup_cache: tuple[int, list[list[int]]] | None = None


def duplicates() -> list[list[int]]:
    """Groups of near-identical pictures (file ids), biggest group first. Cached until pictures change."""
    global _dup_cache
    ids, mat = index.matrix()
    if _dup_cache and _dup_cache[0] == index.version:
        return _dup_cache[1]
    n = len(ids)
    parent = list(range(n))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for start in range(0, n, 1024):  # blocks keep memory flat on big libraries
        # unit vectors cannot overflow; some Windows BLAS builds still raise a false overflow flag
        with np.errstate(over="ignore"):
            sims = mat[start:start + 1024] @ mat.T
        for a, b in zip(*np.nonzero(sims >= DUP_CANDIDATE)):
            a += start
            if a >= b:
                continue
            ha, hb = _dhash(int(ids[a])), _dhash(int(ids[b]))
            if ha is not None and hb is not None and (ha ^ hb).bit_count() <= DUP_MAX_BITS:
                parent[root(a)] = root(b)
    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(root(i), []).append(int(ids[i]))
    out = sorted((g for g in groups.values() if len(g) > 1), key=len, reverse=True)
    _dup_cache = (index.version, out)
    return out
