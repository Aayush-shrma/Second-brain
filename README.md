# 🧠 Second Brain: Local AI Memory Layer

Second Brain is a premium, fully offline native desktop utility designed to act as your local memory layer. It silently indexes your files, screenshots, and browser history, enabling you to semantically search and run Q&A synthesis on your local data using local Large Language Models (LLMs)—ensuring 100% data privacy.

---

## ✨ Features

*   **🔍 Semantic Vector Search**: Powered by ChromaDB and local `sentence-transformers` embeddings, enabling conceptual matches that go beyond keyword search.
*   **💬 Local AI Q&A Synthesis**: Connects to your local **Ollama** server (`llama3.2` or `phi3`) to summarize docs, answer queries, and cite sources from your context.
*   **🖼️ Screenshot & Image OCR**: Extract text from screenshots and photos using **Tesseract OCR** and parse EXIF details dynamically, making your screenshots fully searchable.
*   **🌐 Browser History Integration**: Syncs and index browser history visits, allowing you to ask questions about websites you've visited alongside local files.
*   **🖥️ Chromeless Desktop Window**: Launches via Microsoft Edge App Mode, providing a beautiful native OS application experience.
*   **⌨️ Spotlight Overlay Hotkey (`Ctrl + Shift + Space`)**: Summon an instant overlay search bar from anywhere in your OS to search your memories in real time.
*   **🔋 Background Tray Daemon**: Runs silently as a background service without terminal clutter. Start, pause, force-sync, or quit services via the system tray.

---

## 🛠️ Architecture & Tech Stack

Second Brain uses a lightweight, local-first architecture:

```
                  ┌────────────────────────────────────────┐
                  │          React SPA Dashboard           │
                  │   (Glassmorphic, Tailwind, WebSockets) │
                  └───────────────────▲────────────────────┘
                                      │
                                      ▼ API / WS
                  ┌────────────────────────────────────────┐
                  │            FastAPI Backend             │
                  │          (Python, Uvicorn)             │
                  └──────▲────────────▲────────────▲───────┘
                         │            │            │
                         ▼            ▼            ▼
                  ┌────────────┐┌────────────┐┌────────────┐
                  │   SQLite   ││  ChromaDB  ││   Ollama   │
                  │ (Metadata, ││   Vector   ││   (Local   │
                  │  History)  ││ Embeddings)││    LLM)    │
                  └────────────┘└────────────┘└────────────┘
```

*   **Frontend**: React (Single Page Application), Tailwind CSS (for styling), and Glassmorphism design system.
*   **Backend**: FastAPI, Uvicorn, and Python.
*   **Database**: SQLite (for file metadata, exclusions, and chat logs) and ChromaDB (for high-dimensional vector embeddings).
*   **Local AI Models**: `sentence-transformers/all-MiniLM-L6-v2` for embeddings and `llama3.2` (via Ollama) for text generation.
*   **OCR Engine**: Tesseract OCR for text extraction.
*   **Watchers**: Python `watchdog` to monitor watched folders (Desktop, Documents, Downloads) in real-time.

---

## 📋 Prerequisites

To run Second Brain, ensure you have the following installed on your local host:

1.  **Python 3.10+**: Ensure Python is added to your system `PATH`.
2.  **Ollama**:
    *   Download from [Ollama's website](https://ollama.com).
    *   Pull the default model in your shell:
        ```bash
        ollama pull llama3.2
        ```
3.  **Tesseract OCR** (For screenshot text indexing):
    *   **Windows**: Install via winget:
        ```powershell
        winget install UB-Mannheim.TesseractOCR --silent
        ```
        *Note: The backend automatically scans standard directories for `tesseract.exe` dynamically.*

---

## 🚀 Quick Start Guide

### 1. Clone & Set Up Directory
Clone the repository and navigate into the project directory:
```bash
git clone https://github.com/YOUR_USERNAME/second-brain.git
cd second-brain
```

### 2. Install Python Dependencies
Create a virtual environment and install the required modules:
```bash
python -m venv .venv
# On Windows
.venv\Scripts\activate
# On macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt
```

### 3. Generate Shortcut and Assets
Set up the custom app icon and create a desktop shortcut named **Second Brain**:
```bash
python create_shortcut.py
```

### 4. Run the Application
Launch the background daemon and open the native app window:
```bash
python run_app.py
```
*Alternatively, you can just double-click the **Second Brain** shortcut created on your desktop!*

---

## 📁 Repository Structure

```
├── backend/
│   ├── ai_search.py     # Search merging and Ollama synthesis
│   ├── browser.py       # Browser history crawler and database parsing
│   ├── config.py        # System configurations loader
│   ├── embedder.py      # Embedding model manager (sentence-transformers)
│   ├── indexer.py       # File parsers (PDF, DOCX, TXT, OCR Images)
│   ├── main.py          # FastAPI application server & endpoints
│   ├── sqlite_db.py     # SQLite schema and connections
│   ├── startup.py       # Windows Registry login run registration
│   ├── tray.py          # Background daemon tray menu & notification center
│   ├── vector_db.py     # ChromaDB collection wrapper
│   └── watcher.py       # Watchdog filesystem observer
├── frontend/
│   └── index.html       # Single-file React SPA and design system dashboard
├── requirements.txt     # Python package declarations
├── run_app.py           # Application launcher script
├── create_shortcut.py   # Windows shortcut and custom icon setup helper
└── README.md            # Project documentation
```

---

## 🛡️ Privacy and Offline Guarantee

Second Brain stores all information locally:
*   Your documents, pictures, and screenshots never leave your system.
*   Embeddings are generated locally on your CPU/GPU.
*   Synthesis is computed entirely offline using local Ollama LLMs.
*   Zero external cloud dependencies.
