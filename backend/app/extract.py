"""Turn a file on disk into text, one (page, text) pair per page or section."""

import logging
from pathlib import Path

from .config import settings

log = logging.getLogger(__name__)

TEXT_EXT = {
    ".txt", ".md", ".markdown", ".rst", ".log", ".org", ".tex",
}
CODE_EXT = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".html", ".css", ".scss", ".java", ".kt", ".c", ".h",
    ".cpp", ".hpp", ".cs", ".go", ".rs", ".rb", ".php", ".swift", ".sh", ".ps1", ".sql", ".ejs",
    ".vue", ".svelte", ".lua", ".dart",
}
DATA_EXT = {".csv", ".tsv", ".json", ".yaml", ".yml", ".toml", ".ini", ".xml"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
DOC_EXT = {".docx"}
PDF_EXT = {".pdf"}

SUPPORTED = TEXT_EXT | CODE_EXT | DATA_EXT | IMAGE_EXT | DOC_EXT | PDF_EXT

SKIP_DIRS = {
    "node_modules", ".git", ".venv", "venv", "env", "__pycache__", ".next", "dist", "build",
    ".cache", ".idea", ".vscode", "site-packages", "AppData", "$RECYCLE.BIN", ".gradle", "target",
}


def kind_of(ext: str) -> str | None:
    ext = ext.lower()
    if ext in PDF_EXT:
        return "pdf"
    if ext in IMAGE_EXT:
        return "image"
    if ext in DOC_EXT or ext in TEXT_EXT:
        return "doc"
    if ext in CODE_EXT:
        return "code"
    if ext in DATA_EXT:
        return "data"
    return None


def should_skip(path: Path) -> bool:
    return any(part in SKIP_DIRS or part.startswith(".") and part not in (".", "..") for part in path.parts[:-1])


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8", "utf-16", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="ignore")


def _pdf(path: Path) -> list[tuple[int | None, str]]:
    from pypdf import PdfReader

    reader = PdfReader(path)
    pages, scanned = [], []
    for i, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:  # one broken page should not sink the file
            text = ""
        if text.strip():
            pages.append((i, text))
        else:
            scanned.append(i)
    if scanned and settings.ocr:
        pages += _ocr_pdf_pages(path, scanned[: settings.ocr_pdf_pages])
        pages.sort(key=lambda p: p[0])
    return pages


def _ocr_pdf_pages(path: Path, page_numbers: list[int]) -> list[tuple[int | None, str]]:
    """Scanned PDFs (mark sheets, receipts, phone scans) have no text layer: render and OCR them."""
    import pypdfium2 as pdfium

    out = []
    doc = pdfium.PdfDocument(str(path))
    try:
        for n in page_numbers:
            try:
                img = doc[n - 1].render(scale=2).to_numpy()  # ~144 dpi, enough for printed text
                text = _ocr(img)
            except Exception as e:
                log.info("OCR failed on %s page %d: %s", path, n, e)
                continue
            if text.strip():
                out.append((n, text))
    finally:
        doc.close()
    return out


def _docx(path: Path) -> str:
    import docx

    d = docx.Document(str(path))
    parts = [p.text for p in d.paragraphs]
    for table in d.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(parts)


_ocr_engine = None


def _ocr(img) -> str:
    """OCR an image file path or a numpy RGB array."""
    global _ocr_engine
    if _ocr_engine is None:
        from rapidocr_onnxruntime import RapidOCR

        _ocr_engine = RapidOCR()
    result, _ = _ocr_engine(str(img) if isinstance(img, Path) else img)
    if not result:
        return ""
    # result rows: [box, text, score]; sort top-to-bottom, then left-to-right
    rows = sorted(result, key=lambda r: (round(r[0][0][1] / 12), r[0][0][0]))
    return "\n".join(r[1] for r in rows if float(r[2]) > 0.5)


def extract(path: Path) -> list[tuple[int | None, str]]:
    ext = path.suffix.lower()
    if ext in PDF_EXT:
        return _pdf(path)
    if ext in DOC_EXT:
        return [(None, _docx(path))]
    if ext in IMAGE_EXT:
        return [(None, _ocr(path))] if settings.ocr else []
    return [(None, _read_text(path))]


def chunk(pages: list[tuple[int | None, str]], size: int, overlap: int) -> list[tuple[int | None, str]]:
    """Split text into overlapping chunks, preferring paragraph and sentence boundaries."""
    out: list[tuple[int | None, str]] = []
    for page, text in pages:
        text = "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").split("\n"))
        text = "\n".join(l for l in text.split("\n\n\n") if l)
        start = 0
        n = len(text)
        while start < n:
            end = min(start + size, n)
            if end < n:
                window = text[start:end]
                for sep in ("\n\n", "\n", ". ", " "):
                    cut = window.rfind(sep)
                    if cut > size * 0.5:
                        end = start + cut + len(sep)
                        break
            piece = text[start:end].strip()
            if piece:
                out.append((page, piece))
            if end >= n:
                break
            start = max(end - overlap, start + 1)
    return out
