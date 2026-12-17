"""Runtime settings. Everything can be overridden with SB_* environment variables or backend/.env."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SB_", env_file=ENV_FILE, extra="ignore")

    # Where the index lives. One SQLite file, nothing else.
    data_dir: Path = Path.home() / ".second-brain"

    # Embedding model (runs locally through ONNX, ~65 MB download on first use).
    embed_model: str = "BAAI/bge-small-en-v1.5"
    embeddings: bool = True

    # OCR for screenshots, photos and scanned PDF pages (RapidOCR, runs locally).
    ocr: bool = True
    ocr_pdf_pages: int = 40  # scanned pages OCR'd per PDF; OCR is ~1 s a page

    # Search photos by what they show (CLIP, runs locally, ~350 MB download on first use).
    visual: bool = True
    clip_text_model: str = "Qdrant/clip-ViT-B-32-text"
    clip_image_model: str = "Qdrant/clip-ViT-B-32-vision"

    # Answer generation: xAI (Grok) or Groq if a key is set, otherwise Ollama if it is running.
    xai_api_key: str = ""
    xai_model: str = ""  # picked automatically from your account's models when empty
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-20b"
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"

    max_file_mb: float = 25.0
    chunk_chars: int = 900
    chunk_overlap: int = 150

    @property
    def db_path(self) -> Path:
        return self.data_dir / "brain.db"


settings = Settings()
settings.data_dir.mkdir(parents=True, exist_ok=True)


def save_env(values: dict[str, str]) -> None:
    """Write SB_* keys into backend/.env, keeping any other lines that are already there."""
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    pending = {f"SB_{k.upper()}": v for k, v in values.items()}
    out = []
    for line in lines:
        key = line.split("=", 1)[0].strip()
        if key in pending:
            out.append(f"{key}={pending.pop(key)}")
        else:
            out.append(line)
    out += [f"{k}={v}" for k, v in pending.items()]
    ENV_FILE.write_text("\n".join(out) + "\n", encoding="utf-8")
    for k, v in values.items():
        setattr(settings, k, v)
