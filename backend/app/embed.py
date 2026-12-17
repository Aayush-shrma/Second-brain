"""Local text embeddings (fastembed / ONNX) and an in-memory vector index over all chunks."""

import logging
import os
import threading

import numpy as np

from . import db
from .config import settings

log = logging.getLogger(__name__)

_model = None
_model_lock = threading.Lock()
_model_error: str | None = None


def model():
    """Load the embedding model once. Returns None if embeddings are off or the model failed to load."""
    global _model, _model_error
    if not settings.embeddings or _model_error:
        return None
    if _model is None:
        with _model_lock:
            if _model is None:
                try:
                    from fastembed import TextEmbedding

                    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
                    _model = TextEmbedding(settings.embed_model, cache_dir=str(settings.data_dir / "models"))
                except Exception as e:  # no network on first run, etc.
                    _model_error = str(e)
                    log.warning("Embeddings disabled: %s", e)
                    return None
    return _model


def status() -> dict:
    return {"enabled": settings.embeddings, "loaded": _model is not None, "error": _model_error}


def _normalize(m: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    norms[norms == 0] = 1
    return (m / norms).astype(np.float32)


def embed_passages(texts: list[str]) -> np.ndarray | None:
    m = model()
    if m is None or not texts:
        return None
    return _normalize(np.array(list(m.passage_embed(texts, batch_size=32))))


def embed_query(text: str) -> np.ndarray | None:
    m = model()
    if m is None:
        return None
    return _normalize(np.array(list(m.query_embed([text]))))[0]


_indexes: list["VectorIndex"] = []


def mark_dirty() -> None:
    """Files changed: every vector index reloads on its next search."""
    for i in _indexes:
        i.mark_dirty()


class VectorIndex:
    """All chunk embeddings in one matrix. Rebuilt lazily after the indexer changes anything."""

    def __init__(self, sql: str = "SELECT id, embedding FROM chunks WHERE embedding IS NOT NULL") -> None:
        self._sql = sql
        _indexes.append(self)
        self._lock = threading.Lock()
        self._dirty = True
        self.version = 0  # bumps on every reload, so derived caches know when to refresh
        self._ids = np.empty(0, dtype=np.int64)
        self._mat = np.empty((0, 0), dtype=np.float32)

    def mark_dirty(self) -> None:
        self._dirty = True

    def _load(self) -> None:
        rows = db.conn().execute(self._sql).fetchall()
        if rows:
            self._ids = np.array([r[0] for r in rows], dtype=np.int64)
            self._mat = np.vstack([np.frombuffer(r[1], dtype=np.float32) for r in rows])
        else:
            self._ids = np.empty(0, dtype=np.int64)
            self._mat = np.empty((0, 0), dtype=np.float32)
        self._dirty = False
        self.version += 1

    def matrix(self) -> tuple[np.ndarray, np.ndarray]:
        """(ids, vectors), reloaded first if anything changed."""
        with self._lock:
            if self._dirty:
                self._load()
            return self._ids, self._mat

    def search(self, q: np.ndarray, k: int, allowed: set[int] | None = None) -> list[tuple[int, float]]:
        ids, mat = self.matrix()
        if not len(ids):
            return []
        scores = mat @ q
        if allowed is not None:
            mask = np.isin(ids, np.fromiter(allowed, dtype=np.int64, count=len(allowed)))
            scores = np.where(mask, scores, -np.inf)
        k = min(k, len(ids))
        top = np.argpartition(-scores, k - 1)[:k]
        top = top[np.argsort(-scores[top])]
        return [(int(ids[i]), float(scores[i])) for i in top if np.isfinite(scores[i])]


index = VectorIndex()
