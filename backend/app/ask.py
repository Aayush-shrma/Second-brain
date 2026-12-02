"""Answer a question from your own files, citing them. xAI or Groq if a key is set, else a local Ollama."""

import json
from typing import AsyncIterator

import httpx

from .config import save_env, settings
from .search import file_row, search_chunks

SYSTEM = """You answer questions using ONLY the user's own files, given below as numbered excerpts.
Rules:
- Cite every claim with the excerpt number in square brackets, like [1] or [2][3].
- If the excerpts do not contain the answer, say so plainly in one sentence. Do not guess.
- Be brief: a direct answer first, then supporting detail only if it helps.
- Plain text and simple markdown lists only."""


CLOUD = {
    "xai": {"label": "xAI Grok", "base": "https://api.x.ai/v1", "prefix": "xai-"},
    "groq": {"label": "Groq", "base": "https://api.groq.com/openai/v1", "prefix": "gsk_"},
}


def _pick_xai_model(ids: list[str]) -> str:
    """Prefer a fast, cheap text model; skip image, video and embedding models."""
    text = [i for i in ids if "grok" in i and not any(x in i for x in ("image", "imagine", "video", "vision", "embed"))]
    for want in ("fast", "mini"):
        # newest first; non-reasoning variants answer sooner, which suits short cited answers
        hits = sorted((i for i in text if want in i), key=lambda i: ("non-reasoning" in i, i), reverse=True)
        if hits:
            return hits[0]
    return sorted(text, reverse=True)[0] if text else (ids[0] if ids else "")


async def connect_key(key: str) -> dict:
    """Check a pasted API key against its provider, then save it to backend/.env."""
    key = key.strip().strip('"').strip("'")
    name = next((n for n, c in CLOUD.items() if key.startswith(c["prefix"])), None)
    if name is None:
        raise ValueError("That doesn't look like an xAI key (starts with xai-) or a Groq key (starts with gsk_).")
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.get(f"{CLOUD[name]['base']}/models", headers={"Authorization": f"Bearer {key}"})
    if r.status_code in (401, 403) or (r.status_code == 400 and "key" in r.text.lower()):
        raise ValueError(f"{CLOUD[name]['label']} rejected this key. Check it was copied in full and is still active.")
    if r.status_code != 200:
        raise ValueError(f"{CLOUD[name]['label']} returned {r.status_code}: {r.text[:200]}")
    ids = [m["id"] for m in r.json().get("data", [])]
    if name == "xai":
        model = settings.xai_model if settings.xai_model in ids else _pick_xai_model(ids)
        save_env({"xai_api_key": key, "xai_model": model})
    else:
        model = settings.groq_model if settings.groq_model in ids else next(
            (i for i in ids if "llama" in i or "gpt-oss" in i), ids[0] if ids else settings.groq_model)
        save_env({"groq_api_key": key, "groq_model": model})
    return {"name": name, "model": model}


def disconnect() -> None:
    save_env({"xai_api_key": "", "groq_api_key": ""})


async def provider() -> dict:
    if settings.xai_api_key:
        return {"name": "xai", "model": settings.xai_model}
    if settings.groq_api_key:
        return {"name": "groq", "model": settings.groq_model}
    try:
        async with httpx.AsyncClient(timeout=1.5) as client:
            r = await client.get(f"{settings.ollama_url}/api/tags")
            if r.status_code == 200:
                names = [m["name"] for m in r.json().get("models", [])]
                model = next((n for n in names if n.split(":")[0] == settings.ollama_model.split(":")[0]),
                             names[0] if names else None)
                if model:
                    return {"name": "ollama", "model": model}
    except httpx.HTTPError:
        pass
    return {"name": None, "model": None}


def gather_context(question: str, max_chunks: int = 8, max_per_file: int = 3) -> list[dict]:
    hits = search_chunks(question, k=max_chunks * 3)
    per_file: dict[int, int] = {}
    sources = []
    for h in hits:
        if per_file.get(h.file_id, 0) >= max_per_file or not h.text.strip():
            continue
        f = file_row(h.file_id)
        if f is None:
            continue
        per_file[h.file_id] = per_file.get(h.file_id, 0) + 1
        sources.append({"n": len(sources) + 1, "file_id": f["id"], "name": f["name"], "path": f["path"],
                        "kind": f["kind"], "page": h.page, "text": h.text})
        if len(sources) >= max_chunks:
            break
    return sources


def _prompt(question: str, sources: list[dict]) -> list[dict]:
    blocks = []
    for s in sources:
        where = f"{s['name']}" + (f", page {s['page']}" if s["page"] else "")
        blocks.append(f"[{s['n']}] ({where})\n{s['text']}")
    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": "Excerpts:\n\n" + "\n\n---\n\n".join(blocks) + f"\n\nQuestion: {question}"},
    ]


async def _cloud(name: str, messages: list[dict]) -> AsyncIterator[str]:
    """Stream from an OpenAI-compatible chat API (xAI or Groq)."""
    key = settings.xai_api_key if name == "xai" else settings.groq_api_key
    model = settings.xai_model if name == "xai" else settings.groq_model
    async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=15)) as client:
        async with client.stream(
            "POST", f"{CLOUD[name]['base']}/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": model, "messages": messages, "stream": True, "temperature": 0.2},
        ) as r:
            if r.status_code != 200:
                body = (await r.aread()).decode(errors="ignore")[:300]
                raise RuntimeError(f"{CLOUD[name]['label']} returned {r.status_code}: {body}")
            async for line in r.aiter_lines():
                if not line.startswith("data: ") or line == "data: [DONE]":
                    continue
                delta = json.loads(line[6:])["choices"][0].get("delta", {}).get("content")
                if delta:
                    yield delta


async def _ollama(model: str, messages: list[dict]) -> AsyncIterator[str]:
    async with httpx.AsyncClient(timeout=120) as client:
        async with client.stream("POST", f"{settings.ollama_url}/api/chat",
                                 json={"model": model, "messages": messages, "stream": True,
                                       "options": {"temperature": 0.2}}) as r:
            if r.status_code != 200:
                raise RuntimeError(f"Ollama returned {r.status_code}")
            async for line in r.aiter_lines():
                if line.strip():
                    msg = json.loads(line).get("message", {}).get("content")
                    if msg:
                        yield msg


async def answer(question: str) -> AsyncIterator[dict]:
    """Yields events: sources, then token*, then done (or error)."""
    sources = gather_context(question)
    yield {"type": "sources", "sources": [{k: v for k, v in s.items()} for s in sources]}
    if not sources:
        from . import db

        has_files = db.conn().execute("SELECT 1 FROM files LIMIT 1").fetchone() is not None
        yield {"type": "token", "text": "Nothing in your indexed files matches that question." if has_files else
               "There are no files to answer from yet. Add a folder on the left, wait for it to finish "
               "reading, then ask again."}
        yield {"type": "done"}
        return
    p = await provider()
    if p["name"] is None:
        yield {"type": "no_llm"}
        yield {"type": "done"}
        return
    yield {"type": "provider", **p}
    messages = _prompt(question, sources)
    try:
        stream = _ollama(p["model"], messages) if p["name"] == "ollama" else _cloud(p["name"], messages)
        async for tok in stream:
            yield {"type": "token", "text": tok}
    except Exception as e:
        yield {"type": "error", "message": str(e)}
    yield {"type": "done"}
