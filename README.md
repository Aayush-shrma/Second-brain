# Second Brain

Find anything on your PC by describing it. Second Brain reads the folders you choose (notes, PDFs, Word files, code, screenshots) and lets you:

- **Search by meaning, not only by words.** "workout routine for legs" finds `gym.md` even though it never says "workout".
- **Find photos by what they show.** A local CLIP model looks at every picture, so "photo of minecraft" or "me eating pizza" finds it even with no text in it. Text inside images is read with OCR too, so "that screenshot with the python error" works.
- **Search with a picture.** Paste (`Ctrl+V`), drop or pick an image and get every picture that looks like it.
- **Your pictures, sorted for you.** The home screen groups images into Games, Code, Chats, People, Websites, Charts, Receipts and more, with no tagging on your part.
- **Says when, finds when.** "screenshots from last week", "minecraft in august" or "notes from 2025" read the time out of the query and filter by it.
- **Near-duplicate finder.** Pictures that are almost identical are grouped with how much space they take, so you can clear them out in Explorer (nothing is deleted by the app).
- **Scanned PDFs are searchable.** Pages with no text layer (mark sheets, phone scans) are OCR'd.
- **Types like you talk.** "sem 5 results" also matches "Semester V" and "marksheet"; saying "pdf" or "photo" lifts that kind of file.
- **Ask questions and get answers that cite your files.** Every claim links to the passage it came from. With no AI model connected, you still get the best matching passages.
- **Stay current on its own.** Folders are watched, so new, edited, moved and deleted files are picked up within seconds.
- **See related files** for anything you open.

Indexing and search run entirely on your machine. The only thing that can leave it is the question plus a few matching passages, and only if you choose xAI or Groq for answers. Use Ollama to keep that local too.

## How it works

```
React + TypeScript UI ──► FastAPI ──► SQLite (one file)
                              │        ├─ FTS5 index ........ keyword search (BM25)
                              │        ├─ chunk embeddings .. meaning search (bge-small, ONNX, local)
                              │        └─ image embeddings .. picture search (CLIP ViT-B/32, local)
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

The first run creates the Python environment, builds the interface and downloads the embedding models (65 MB for text, ~600 MB for picture search; turn that off with `SB_VISUAL=false`). Then open http://127.0.0.1:8765 and add a folder.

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
| `Ctrl+V` | Search with the picture on your clipboard |
| `Esc` | Close preview / clear |

## Stack

FastAPI · SQLite FTS5 · fastembed (bge-small-en-v1.5, CLIP ViT-B/32) · RapidOCR · pypdfium2 · watchdog · Groq / Ollama · React 19 · TypeScript · Tailwind v4 · Vite
