import os
import uuid
import json
import time
import asyncio
import traceback
from datetime import datetime
from PIL import Image

from backend.config import get_setting
import backend.config as config
from backend.sqlite_db import get_db_connection
from backend.embedder import embed_text
from backend.vector_db import add_embedding, delete_embedding

# Async Queue for background tagging
tagging_queue = asyncio.Queue()
MAIN_EVENT_LOOP = None

# Graceful library imports
EXTRACTORS = {}

# PDF Extractor
try:
    import pdfplumber
    def extract_pdf(filepath):
        text = ""
        with pdfplumber.open(filepath) as pdf:
            for page in pdf.pages[:20]: # Limit to first 20 pages for size control
                page_text = page.extract_text()
                if page_text:
                    text += page_text + "\n"
        return text.strip()
    EXTRACTORS[".pdf"] = extract_pdf
except Exception as e:
    print(f"pdfplumber not available: {e}")

# DOCX Extractor
try:
    import docx
    def extract_docx(filepath):
        doc = docx.Document(filepath)
        text = []
        for para in doc.paragraphs:
            text.append(para.text)
        return "\n".join(text).strip()
    EXTRACTORS[".docx"] = extract_docx
except Exception as e:
    print(f"python-docx not available: {e}")

# PPTX Extractor
try:
    import pptx
    def extract_pptx(filepath):
        prs = pptx.Presentation(filepath)
        text = []
        for slide in prs.slides:
            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text:
                    text.append(shape.text)
        return "\n".join(text).strip()
    EXTRACTORS[".pptx"] = extract_pptx
except Exception as e:
    print(f"python-pptx not available: {e}")

# XLSX Extractor
try:
    import openpyxl
    def extract_xlsx(filepath):
        wb = openpyxl.load_workbook(filepath, data_only=True, read_only=True)
        text = []
        for sheet in wb.worksheets[:5]: # Limit to first 5 sheets
            for row in sheet.iter_rows(values_only=True):
                row_str = " ".join([str(cell) for cell in row if cell is not None])
                if row_str.strip():
                    text.append(row_str)
        return "\n".join(text).strip()
    EXTRACTORS[".xlsx"] = extract_xlsx
except Exception as e:
    print(f"openpyxl not available: {e}")

# Robust Image Metadata and OCR Extractor
def extract_image_data(filepath):
    filename = os.path.basename(filepath)
    try:
        from PIL import Image, ExifTags
        img = Image.open(filepath)
        width, height = img.size
        format_name = img.format
        
        info_lines = [
            f"Image File: {filename}",
            f"Format: {format_name}",
            f"Dimensions: {width}x{height} pixels",
        ]
        
        # Extract EXIF metadata
        exif_data = {}
        try:
            exif = img._getexif()
            if exif:
                for tag, value in exif.items():
                    decoded = ExifTags.TAGS.get(tag, tag)
                    exif_data[decoded] = value
        except Exception:
            pass
            
        if exif_data:
            # Capture date taken, camera model, etc.
            date_taken = exif_data.get("DateTimeOriginal") or exif_data.get("DateTime")
            camera = exif_data.get("Model")
            make = exif_data.get("Make")
            software = exif_data.get("Software")
            
            if date_taken:
                info_lines.append(f"Date Taken: {date_taken}")
            if camera:
                info_lines.append(f"Camera Model: {camera}")
            if make:
                info_lines.append(f"Manufacturer: {make}")
            if software:
                info_lines.append(f"Software: {software}")
                
        # Try OCR as well
        ocr_text = ""
        try:
            import pytesseract
            if os.name == "nt":
                # Typical Windows Tesseract installation folders
                standard_paths = [
                    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
                    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Tesseract-OCR", "tesseract.exe"),
                    os.path.join(os.environ.get("USERPROFILE", ""), "AppData", "Local", "Tesseract-OCR", "tesseract.exe"),
                ]
                for p in standard_paths:
                    if p and os.path.exists(p):
                        pytesseract.pytesseract.tesseract_cmd = p
                        break
            ocr_text = pytesseract.image_to_string(img).strip()
        except Exception as ocr_err:
            print(f"OCR execution failed: {ocr_err}")
            
        if ocr_text:
            info_lines.append(f"Extracted Image Text (OCR):\n{ocr_text}")
        else:
            info_lines.append("No readable text found inside image.")
            
        return "\n".join(info_lines)
    except Exception as e:
        return f"Image file metadata extraction failed: {filename}. Error: {str(e)}"

for ext in [".png", ".jpg", ".jpeg", ".webp", ".tiff", ".tif", ".bmp", ".gif"]:
    EXTRACTORS[ext] = extract_image_data

# Media Metadata Extractor
try:
    import mutagen
    def extract_media(filepath):
        try:
            audio = mutagen.File(filepath)
            if audio:
                info = audio.info
                duration = getattr(info, "length", 0)
                bitrate = getattr(info, "bitrate", 0)
                meta_str = f"Media Metadata:\nFilename: {os.path.basename(filepath)}\nDuration: {int(duration)} seconds\nBitrate: {bitrate} bps"
                return meta_str
        except Exception:
            pass
        return f"Media file: {os.path.basename(filepath)}"
    for ext in [".mp3", ".wav", ".mp4", ".m4a", ".mkv", ".avi", ".mov"]:
        EXTRACTORS[ext] = extract_media
except Exception as e:
    print(f"mutagen media extractor not available: {e}")

# Plain Text Extractor
def extract_text_file(filepath):
    try:
        with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
            return f.read(100000) # Read up to 100KB
    except Exception as e:
        print(f"Error reading text file {filepath}: {e}")
        return ""

for ext in [".txt", ".md", ".py", ".js", ".ts", ".jsx", ".tsx", ".json", ".yaml", ".yml", ".html", ".css", ".ini", ".cfg", ".bat", ".sh"]:
    EXTRACTORS[ext] = extract_text_file


def chunk_text(text, chunk_size=512, overlap=100):
    """
    Splits text into chunks of roughly chunk_size words (approximate tokens).
    """
    words = text.split()
    chunks = []
    
    if len(words) <= chunk_size:
        return [text]
        
    start = 0
    while start < len(words):
        end = start + chunk_size
        chunk = " ".join(words[start:end])
        chunks.append(chunk)
        start += chunk_size - overlap
        
    return chunks

def index_file(filepath):
    """
    Main pipeline to parse, chunk, embed, and index a single file.
    """
    if not os.path.exists(filepath):
        print(f"File does not exist: {filepath}")
        return False
        
    # Check exclusions
    filename = os.path.basename(filepath)
    ext = os.path.splitext(filename)[1].lower()
    
    # Check manual and auto exclusions
    exclusions = get_setting("exclusions", [])
    for exclusion in exclusions:
        exc_type = exclusion.get("type")
        value = exclusion.get("value", "")
        if exc_type == "folder" and value in filepath:
            return False
        if exc_type == "extension" and ext == value.lower():
            return False
        if exc_type == "keyword" and value.lower() in filename.lower():
            return False
            
    stat = os.stat(filepath)
    size_bytes = stat.st_size
    created_at = datetime.fromtimestamp(stat.st_ctime).isoformat()
    modified_at = datetime.fromtimestamp(stat.st_mtime).isoformat()
    
    # Read text
    text_content = ""
    extractor = EXTRACTORS.get(ext)
    if extractor:
        try:
            text_content = extractor(filepath)
        except Exception as e:
            print(f"Extractor failed for {filepath}: {e}")
            text_content = ""
    else:
        # Fallback to plain text if readable
        if size_bytes < 500000: # under 500KB
            text_content = extract_text_file(filepath)
            
    if not text_content:
        # Save structural metadata even if no text content is extracted
        text_content = f"Binary or unreadable file: {filename}"
        
    # Preview text (first 300 chars)
    preview_text = text_content[:300].strip()
    
    # Determine general filetype category
    filetype = "unknown"
    if ext in [".pdf"]: filetype = "pdf"
    elif ext in [".docx", ".doc"]: filetype = "docx"
    elif ext in [".pptx", ".ppt"]: filetype = "pptx"
    elif ext in [".xlsx", ".xls"]: filetype = "xlsx"
    elif ext in [".png", ".jpg", ".jpeg", ".webp", ".gif", ".tiff", ".tif", ".bmp"]: filetype = "image"
    elif ext in [".mp4", ".mkv", ".avi", ".mov"]: filetype = "video"
    elif ext in [".mp3", ".wav", ".m4a"]: filetype = "audio"
    elif ext in [".py", ".js", ".ts", ".jsx", ".tsx", ".json", ".yaml", ".yml", ".html", ".css", ".bat", ".sh"]: filetype = "code"
    elif ext in [".md"]: filetype = "md"
    elif ext in [".zip", ".rar", ".7z", ".tar", ".gz"]: filetype = "zip"
    
    # 1. Chunk and embed text
    chunks = chunk_text(text_content)
    chroma_ids = []
    
    for i, chunk in enumerate(chunks):
        chunk_id = f"{uuid.uuid4()}"
        chroma_ids.append(chunk_id)
        
        # Generate embedding vector
        vector = embed_text(chunk)
        
        # Add to vector DB
        metadata = {
            "file_path": filepath,
            "file_type": filetype,
            "chunk_index": i,
            "timestamp": datetime.now().isoformat()
        }
        add_embedding(chunk_id, chunk, vector, metadata)
        
    # 2. Insert into SQLite files table
    file_id = str(uuid.uuid4())
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        # Delete older index if it was previously indexed (replace)
        cursor.execute("SELECT id, chroma_ids FROM files WHERE filepath = ?;", (filepath,))
        old_file = cursor.fetchone()
        if old_file:
            old_file_id = old_file['id']
            try:
                old_chroma = json.loads(old_file['chroma_ids'] or "[]")
                for c_id in old_chroma:
                    delete_embedding(c_id)
            except Exception:
                pass
            cursor.execute("DELETE FROM files WHERE id = ?;", (old_file_id,))
            
        # Write fresh index
        cursor.execute("""
        INSERT INTO files (
            id, filepath, filename, extension, filetype, size_bytes, 
            created_at, modified_at, indexed_at, preview_text, tags, chroma_ids
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """, (
            file_id, filepath, filename, ext, filetype, size_bytes,
            created_at, modified_at, datetime.now().isoformat(),
            preview_text, json.dumps([]), json.dumps(chroma_ids)
        ))
        conn.commit()
    except Exception as e:
        print(f"SQLite transaction failed for indexer: {e}")
        traceback.print_exc()
    finally:
        conn.close()
        
    # 3. Add to Background Auto-Tagging Queue
    loop = MAIN_EVENT_LOOP or asyncio.get_event_loop()
    asyncio.run_coroutine_threadsafe(
        tagging_queue.put({
            "file_id": file_id,
            "filename": filename,
            "first_500_chars": text_content[:500]
        }),
        loop
    )
    
    # 4. CPU Throttling
    try:
        import psutil
        process = psutil.Process(os.getpid())
        cpu = process.cpu_percent(interval=0.05)
        if cpu > 10.0:
            time.sleep(0.5) # sleep to yield control to the OS
    except Exception:
        pass
        
    print(f"Indexed successfully: {filepath} ({len(chunks)} chunks)")
    return True

def purge_file_index(filepath):
    """
    Remove file from indexer SQLite and Vector database.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, chroma_ids FROM files WHERE filepath = ?;", (filepath,))
    row = cursor.fetchone()
    if row:
        file_id = row['id']
        try:
            chroma_ids = json.loads(row['chroma_ids'] or "[]")
            for c_id in chroma_ids:
                delete_embedding(c_id)
        except Exception as e:
            print(f"Error purging embeddings: {e}")
            
        cursor.execute("DELETE FROM files WHERE id = ?;", (file_id,))
        conn.commit()
        print(f"Purged from index: {filepath}")
    conn.close()
