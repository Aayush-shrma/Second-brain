# Second Brain

Find anything on your PC by describing it. Second Brain reads the folders you choose (notes, PDFs, Word files, code, screenshots) and lets you:

- **Search by meaning, not only by words.** "workout routine for legs" finds `gym.md` even though it never says "workout".
- **Find screenshots by what's in them.** Text inside images is read with OCR, so "that screenshot with the python error" works.
- **Ask questions and get answers that cite your files.** Every claim links to the passage it came from. With no AI model connected, you still get the best matching passages.
- **Stay current on its own.** Folders are watched, so new, edited, moved and deleted files are picked up within seconds.
- **See related files** for anything you open.

Indexing and search run entirely on your machine. The only thing that can leave it is the question plus a few matching passages, and only if you choose xAI or Groq for answers. Use Ollama to keep that local too.

## How it works

```
React + TypeScript UI ──► FastAPI ──► SQLite (one file)
                              │        ├─ FTS5 index ........ keyword search (BM25)
                              │        └─ chunk embeddings .. meaning search (bge-small, ONNX, local)
                              ├─ watchdog ...... keeps the index in sync with your folders
                              ├─ RapidOCR ...... text from screenshots and photos
                              └─ Groq / Ollama . written answers with [n] citations
```

Every file is split into overlapping chunks. A search runs BM25 and vector similarity side by side and merges the two rankings with reciprocal rank fusion, so exact names and loose descriptions both work. Results are grouped per file and show the best passage. Similarity cutoffs were tuned against measured bge-small scores, so unrelated files stay out of the results.

## Run it

Needs Python 3.11+ and Node 20+.

```powershell
./start.ps1
```

The first run creates the Python environment, builds the interface and downloads the 65 MB embedding model. Then open http://127.0.0.1:8765 and add a folder.

For written answers, click **Add key** at the bottom left and paste an xAI (Grok) key (`xai-…`) or a Groq key (`gsk_…`). The app checks it with the provider, picks a model and saves it to `backend/.env`. Or run [Ollama](https://ollama.com) with `ollama pull llama3.2` to keep everything local.

### Development

```powershell
cd backend; .venv\Scripts\python -m uvicorn app.main:app --reload --port 8765
cd frontend; npm run dev        # http://localhost:5173, proxies /api to the backend
cd backend; .venv\Scripts\python -m pytest -q
```

## Keyboard

| Key | Action |
| --- | --- |
| `Ctrl+K` | Focus search |
| `Tab` | Switch between Search and Ask |
| `↑` `↓` | Move through results |
| `Enter` | Preview (in Ask: ask) |
| `Ctrl+Enter` | Open the file |
| `Esc` | Close preview / clear |

## Stack

FastAPI · SQLite FTS5 · fastembed (bge-small-en-v1.5) · RapidOCR · watchdog · Groq / Ollama · React 19 · TypeScript · Tailwind v4 · Vite
