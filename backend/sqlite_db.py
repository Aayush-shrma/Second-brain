import sqlite3
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "second_brain.db"

# Ensure data directory exists
os.makedirs(DATA_DIR, exist_ok=True)

def get_db_connection():
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    # Set journal mode to WAL for concurrent read/write optimization
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn

def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # 1. files table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS files (
        id TEXT PRIMARY KEY,
        filepath TEXT UNIQUE,
        filename TEXT,
        extension TEXT,
        filetype TEXT,
        size_bytes INTEGER,
        created_at DATETIME,
        modified_at DATETIME,
        indexed_at DATETIME,
        preview_text TEXT,
        tags TEXT, -- JSON array of strings
        collection_id TEXT,
        chroma_ids TEXT, -- JSON array of string IDs in Vector DB
        is_excluded BOOLEAN DEFAULT 0
    );
    """)
    
    # 2. browser_history table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS browser_history (
        id TEXT PRIMARY KEY,
        url TEXT,
        title TEXT,
        visited_at DATETIME,
        browser TEXT,
        domain TEXT,
        favicon_url TEXT,
        is_excluded BOOLEAN DEFAULT 0,
        content_snippet TEXT
    );
    """)
    
    # 3. collections table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS collections (
        id TEXT PRIMARY KEY,
        name TEXT UNIQUE,
        color TEXT,
        icon TEXT,
        created_at DATETIME,
        rule TEXT -- JSON array of dynamic categorization rules
    );
    """)
    
    # Insert default collections if they don't exist
    cursor.execute("SELECT COUNT(*) FROM collections;")
    if cursor.fetchone()[0] == 0:
        import uuid
        from datetime import datetime
        default_collections = [
            ("Work", "#6C63FF", "Briefcase"),
            ("Personal", "#00D9FF", "User"),
            ("Finance", "#00E5A0", "DollarSign"),
            ("Health", "#FF4D6D", "Heart"),
            ("Learning", "#FFC72C", "BookOpen"),
            ("Media", "#A155B9", "Film"),
            ("Code", "#17A2B8", "Code")
        ]
        for name, color, icon in default_collections:
            cursor.execute(
                "INSERT INTO collections (id, name, color, icon, created_at) VALUES (?, ?, ?, ?, ?);",
                (str(uuid.uuid4()), name, color, icon, datetime.now().isoformat())
            )
            
    # 4. exclusions table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS exclusions (
        id TEXT PRIMARY KEY,
        type TEXT, -- folder, extension, domain, keyword
        value TEXT UNIQUE,
        created_at DATETIME
    );
    """)
    
    # 5. settings table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT
    );
    """)
    
    # 6. chat_sessions table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS chat_sessions (
        id TEXT PRIMARY KEY,
        created_at DATETIME,
        title TEXT,
        messages TEXT -- JSON array of {role, content}
    );
    """)
    
    # 7. embeddings table (Fallback Vector Store)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS embeddings (
        id TEXT PRIMARY KEY,
        document TEXT,
        embedding BLOB, -- numpy serialized array
        metadata TEXT -- JSON string
    );
    """)
    
    # Indices for performance
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_files_indexed_at ON files(indexed_at);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_files_filepath ON files(filepath);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_history_visited_at ON browser_history(visited_at);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_history_url ON browser_history(url);")
    
    conn.commit()
    conn.close()
    print("SQLite database initialized successfully.")

if __name__ == "__main__":
    init_db()
