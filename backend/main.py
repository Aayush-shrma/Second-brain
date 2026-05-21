import os
import sys
import json
import time
import asyncio
import traceback
import mimetypes
from datetime import datetime
from pathlib import Path
from typing import Optional, List

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, BackgroundTasks, Query
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from backend.sqlite_db import get_db_connection, init_db, DB_PATH
from backend.config import get_setting, update_setting, CONFIG_FILE
import backend.config as config
from backend.watcher import watcher_manager
from backend.tray import start_tray_daemon, send_os_notification
from backend.startup import register_startup, unregister_startup
from backend.browser import sync_browser_history
from backend.tagger import extract_tags_and_summary
from backend.indexer import tagging_queue, index_file, purge_file_index
from backend.vector_db import wipe_all_embeddings, count_embeddings
from backend.ai_search import search_files_and_history, generate_local_qna

# Initialize FastAPI App
app = FastAPI(
    title="Second Brain Backend",
    description="Local AI memory layer service",
    version="1.0.0"
)

# CORS Policy configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Track active WebSocket clients
websocket_clients: List[WebSocket] = []

# --- BACKGROUND WORKERS ---

async def auto_tagging_worker():
    """
    Background worker that monitors the tagging_queue, queries Ollama to auto-tag documents,
    saves the tags in SQLite, and alerts connected frontends.
    """
    print("Background Worker: Auto-Tagging loop initialized.")
    while True:
        try:
            item = await tagging_queue.get()
            file_id = item.get("file_id")
            filename = item.get("filename")
            first_500 = item.get("first_500_chars")
            
            print(f"Background Worker: Autotagging file '{filename}'...")
            
            # Run Ollama analysis in a separate thread to prevent blocking
            loop = asyncio.get_running_loop()
            tag_results = await loop.run_in_executor(
                None, extract_tags_and_summary, first_500, filename
            )
            
            category = tag_results.get("category", "Other")
            topics = tag_results.get("topics", [])
            summary = tag_results.get("summary", "")
            
            # Save into SQLite database
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE files SET tags = ?, preview_text = ? WHERE id = ?;",
                (json.dumps(topics), f"[{category.upper()} - {summary}] " + first_500[:250], file_id)
            )
            conn.commit()
            conn.close()
            
            print(f"Background Worker: Categorized '{filename}' as '{category}' -> {topics}")
            
            # Dispatch WebSocket Notification
            payload = {
                "event": "tags_updated",
                "file_id": file_id,
                "category": category,
                "topics": topics,
                "summary": summary
            }
            await broadcast_websocket_message(payload)
            
        except asyncio.CancelledError:
            break
        except Exception as e:
            print(f"Background Worker: Error in auto-tagging: {e}")
            traceback.print_exc()
        finally:
            tagging_queue.task_done()

async def broadcast_websocket_message(message: dict):
    """Sends JSON package to all active WebSocket clients."""
    disconnected = []
    for client in websocket_clients:
        try:
            await client.send_json(message)
        except Exception:
            disconnected.append(client)
            
    for d in disconnected:
        if d in websocket_clients:
            websocket_clients.remove(d)

# --- LIFECYCLE MANAGEMENT ---

@app.on_event("startup")
async def on_startup():
    # 0. Capture main event loop for background thread operations
    import backend.indexer as indexer
    indexer.MAIN_EVENT_LOOP = asyncio.get_running_loop()
    
    # 1. Setup Database
    init_db()
    
    # 2. Start File Watcher
    watcher_manager.start()
    
    # 3. Spawn background workers
    asyncio.create_task(auto_tagging_worker())
    
    # 4. Trigger background browser history sync
    asyncio.create_task(sync_browser_history_async())
    
    # 4.5. Trigger background browser history backfiller
    asyncio.create_task(backfill_history_embeddings())
    
    # 5. Start system tray and keyboard listeners
    start_tray_daemon()
    
    # 6. Pre-download embedding model in the background non-blockingly
    from backend.embedder import load_embedding_model
    asyncio.get_event_loop().run_in_executor(None, load_embedding_model)

async def sync_browser_history_async():
    # Run historical sync in executor
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, sync_browser_history)

async def backfill_history_embeddings():
    """
    Scans the local browser history database and generates semantic embeddings for
    records that aren't yet in the vector database.
    """
    print("Background Worker: History Embedding Backfiller initialized.")
    # Wait a bit for startup tasks (like load_embedding_model) to finish
    await asyncio.sleep(8)
    
    try:
        from backend.vector_db import add_embedding, has_embedding
        from backend.embedder import embed_text
        
        conn = get_db_connection()
        cursor = conn.cursor()
        # Get all non-excluded history rows
        cursor.execute("SELECT id, url, title, visited_at, domain FROM browser_history WHERE is_excluded = 0;")
        rows = cursor.fetchall()
        conn.close()
        
        if not rows:
            print("Background Worker: No browser history found for backfilling.")
            return
            
        print(f"Background Worker: Found {len(rows)} browser history entries. Verifying embeddings...")
        
        unindexed_entries = []
        for r in rows:
            record_id = r['id']
            if not has_embedding(record_id):
                unindexed_entries.append(r)
                
        if not unindexed_entries:
            print("Background Worker: All browser history entries are already embedded.")
            return
            
        print(f"Background Worker: Backfilling embeddings for {len(unindexed_entries)} browser history entries...")
        
        loop = asyncio.get_running_loop()
        success_count = 0
        
        for entry in unindexed_entries:
            record_id = entry['id']
            url = entry['url']
            title = entry['title']
            visited_at = entry['visited_at']
            domain = entry['domain']
            
            text_to_embed = f"Web Page: {title} (Domain: {domain}) - URL: {url}"
            try:
                # Generate embedding non-blockingly
                vector = await loop.run_in_executor(None, embed_text, text_to_embed)
                metadata = {
                    "file_path": url,
                    "file_type": "web",
                    "timestamp": visited_at
                }
                await loop.run_in_executor(None, add_embedding, record_id, text_to_embed, vector, metadata)
                success_count += 1
                
                # Yield control to prevent CPU starvation
                if success_count % 10 == 0:
                    await asyncio.sleep(0.1)
            except Exception as e:
                print(f"Background Worker: Failed to embed {url}: {e}")
                
        print(f"Background Worker: Backfiller finished. Embedded {success_count} browser history visits.")
    except Exception as e:
        print(f"Background Worker: Error in backfill_history_embeddings: {e}")
        traceback.print_exc()

@app.on_event("shutdown")
def on_shutdown():
    watcher_manager.stop()
    print("FastAPI: Server shutting down.")

# --- API TYPES ---

class SearchRequest(BaseModel):
    query: str
    session_id: Optional[str] = None
    filters: Optional[dict] = None

class ConfigUpdateRequest(BaseModel):
    watched_folders: Optional[List[str]] = None
    selected_model: Optional[str] = None
    indexing_paused: Optional[bool] = None

# --- REST ENDPOINTS ---

@app.get("/api/status")
def get_status():
    """
    Retrieves system diagnostics, database tallies, file sizes, and status.
    """
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("SELECT COUNT(*) FROM files;")
        total_files = cursor.fetchone()[0]
        
        cursor.execute("SELECT COUNT(*) FROM browser_history;")
        total_history = cursor.fetchone()[0]
        
        cursor.execute("SELECT COUNT(*) FROM chat_sessions;")
        total_chats = cursor.fetchone()[0]
        
        conn.close()
        
        db_size = os.path.getsize(str(DB_PATH)) if DB_PATH.exists() else 0
        vectors_count = count_embeddings()
        
        # Check Ollama server state
        import urllib.request
        ollama_running = False
        pulled_models = []
        try:
            req = urllib.request.Request("http://localhost:11434/api/tags")
            with urllib.request.urlopen(req, timeout=1.5) as r:
                if r.status == 200:
                    ollama_running = True
                    data = json.loads(r.read().decode())
                    for m in data.get("models", []):
                        pulled_models.append(m.get("name"))
        except Exception:
            ollama_running = False
            
        return {
            "total_files": total_files,
            "total_history": total_history,
            "total_chats": total_chats,
            "vector_embeddings": vectors_count,
            "sqlite_db_size_mb": round(db_size / (1024 * 1024), 2),
            "indexing_paused": config.INDEXING_PAUSED or get_setting("indexing_paused", False),
            "ollama_running": ollama_running,
            "pulled_models": pulled_models,
            "selected_model": get_setting("selected_model", "llama3.2"),
            "watched_folders": get_setting("watched_folders", [])
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/files")
def get_files(
    query: Optional[str] = None,
    filetype: Optional[str] = None,
    page: int = 1,
    limit: int = 50
):
    """Lists indexed files with filters and pagination."""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    offset = (page - 1) * limit
    params = []
    where_clauses = []
    
    if query:
        where_clauses.append("(filename LIKE ? OR preview_text LIKE ?)")
        params.extend([f"%{query}%", f"%{query}%"])
    if filetype:
        where_clauses.append("filetype = ?")
        params.append(filetype)
        
    where_str = " WHERE " + " AND ".join(where_clauses) if where_clauses else ""
    
    # Get total count
    count_query = f"SELECT COUNT(*) FROM files{where_str};"
    cursor.execute(count_query, params)
    total = cursor.fetchone()[0]
    
    # Get rows
    data_query = f"""
    SELECT id, filepath, filename, extension, filetype, size_bytes, indexed_at, preview_text, tags, collection_id 
    FROM files 
    {where_str} 
    ORDER BY indexed_at DESC 
    LIMIT ? OFFSET ?;
    """
    cursor.execute(data_query, params + [limit, offset])
    rows = cursor.fetchall()
    
    files_list = []
    for r in rows:
        files_list.append({
            "id": r['id'],
            "filepath": r['filepath'],
            "filename": r['filename'],
            "extension": r['extension'],
            "filetype": r['filetype'],
            "size_bytes": r['size_bytes'],
            "indexed_at": r['indexed_at'],
            "preview_text": r['preview_text'],
            "tags": json.loads(r['tags'] or "[]"),
            "collection_id": r['collection_id']
        })
        
    conn.close()
    return {
        "total": total,
        "page": page,
        "limit": limit,
        "files": files_list
    }

@app.get("/api/files/{file_id}")
def get_file_detail(file_id: str):
    """Retrieves metadata details of a single indexed file."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM files WHERE id = ?;", (file_id,))
    row = cursor.fetchone()
    conn.close()
    
    if not row:
        raise HTTPException(status_code=404, detail="File index entry not found.")
        
    return {
        "id": row['id'],
        "filepath": row['filepath'],
        "filename": row['filename'],
        "extension": row['extension'],
        "filetype": row['filetype'],
        "size_bytes": row['size_bytes'],
        "created_at": row['created_at'],
        "modified_at": row['modified_at'],
        "indexed_at": row['indexed_at'],
        "preview_text": row['preview_text'],
        "tags": json.loads(row['tags'] or "[]"),
        "collection_id": row['collection_id']
    }

@app.get("/api/files/{file_id}/raw")
def get_file_raw(file_id: str):
    """Streams the raw file directly with correct mime type."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT filepath, filename FROM files WHERE id = ?;", (file_id,))
    row = cursor.fetchone()
    conn.close()
    
    if not row or not os.path.exists(row['filepath']):
        raise HTTPException(status_code=404, detail="Raw file not found on disk.")
        
    filepath = row['filepath']
    filename = row['filename']
    mime_type, _ = mimetypes.guess_type(filepath)
    if not mime_type:
        mime_type = "application/octet-stream"
        
    return FileResponse(filepath, media_type=mime_type, filename=filename)

@app.post("/api/files/{file_id}/open")
def open_file_locally(file_id: str):
    """
    Opens the indexed file natively on the user's host OS using the default registered application.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT filepath, filename FROM files WHERE id = ?;", (file_id,))
    row = cursor.fetchone()
    conn.close()
    
    if not row:
        raise HTTPException(status_code=404, detail="File entry not found in database.")
        
    filepath = row['filepath']
    filename = row['filename']
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail=f"File not found on local disk: {filepath}")
        
    try:
        if sys.platform == "win32":
            os.startfile(filepath)
        elif sys.platform == "darwin":
            import subprocess
            subprocess.Popen(["open", filepath])
        else:
            import subprocess
            subprocess.Popen(["xdg-open", filepath])
            
        # Log opening event to browser_history so it's searchable
        import uuid
        from backend.embedder import embed_text
        from backend.vector_db import add_embedding
        
        visited_at = datetime.now().isoformat()
        record_id = str(uuid.uuid4())
        
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
        INSERT INTO browser_history (
            id, url, title, visited_at, browser, domain, favicon_url, is_excluded
        ) VALUES (?, ?, ?, ?, ?, ?, ?, 0);
        """, (
            record_id, filepath, f"Opened File: {filename}", visited_at, "System", "localhost", "https://www.google.com/s2/favicons?domain=localhost"
        ))
        conn.commit()
        conn.close()
        
        # Add semantic embedding
        text_to_embed = f"Opened File: {filename} at {visited_at} - Local Path: {filepath}"
        try:
            vector = embed_text(text_to_embed)
            metadata = {
                "file_path": filepath,
                "file_type": "web",
                "timestamp": visited_at
            }
            add_embedding(record_id, text_to_embed, vector, metadata)
        except Exception as embed_err:
            print(f"Error generating embedding for file open log: {embed_err}")
            
        return {"status": "success", "message": f"Opened file: {filepath}"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to open file natively: {e}")

@app.get("/api/files/{file_id}/preview")
def get_file_preview(file_id: str):
    """Renders a file thumbnail/preview. Returns base64 PNG or a raw text block."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT filepath, filetype, preview_text FROM files WHERE id = ?;", (file_id,))
    row = cursor.fetchone()
    conn.close()
    
    if not row:
        raise HTTPException(status_code=404, detail="File entry not found.")
        
    filepath = row['filepath']
    filetype = row['filetype']
    preview_text = row['preview_text']
    
    if not os.path.exists(filepath):
        return {"type": "text", "content": f"[File deleted or moved from path: {filepath}]\n\n" + preview_text}
        
    # PDF Preview
    if filetype == "pdf":
        try:
            from pdf2image import convert_from_path
            import base64
            import io
            # Convert first page only
            images = convert_from_path(filepath, first_page=1, last_page=1, dpi=72)
            if images:
                buf = io.BytesIO()
                images[0].save(buf, format="PNG")
                base64_str = base64.b64encode(buf.getvalue()).decode()
                return {"type": "pdf", "content": base64_str}
        except Exception as e:
            print(f"pdf2image preview error: {e}. Fallback to text preview.")
        return {"type": "text", "content": preview_text}
        
    # Image Preview
    elif filetype == "image":
        import base64
        try:
            with open(filepath, "rb") as img_f:
                b_data = img_f.read()
                base64_str = base64.b64encode(b_data).decode()
                return {"type": "image", "content": base64_str}
        except Exception:
            pass
            
    # Fallback/Code/Text Files
    return {"type": "text", "content": preview_text}

@app.delete("/api/files/{file_id}")
def delete_file(file_id: str):
    """Deletes and permanently forgets a file from SQLite and Vector DB."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT filepath FROM files WHERE id = ?;", (file_id,))
    row = cursor.fetchone()
    conn.close()
    
    if not row:
        raise HTTPException(status_code=404, detail="File index entry not found.")
        
    purge_file_index(row['filepath'])
    return {"status": "success", "message": f"Successfully deleted and forgot index for {row['filepath']}"}

@app.get("/api/history")
def get_browser_history(
    query: Optional[str] = None,
    domain: Optional[str] = None,
    page: int = 1,
    limit: int = 50
):
    """Queries indexed browser history with filters and pagination."""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    offset = (page - 1) * limit
    params = []
    where_clauses = ["is_excluded = 0"] # default hide excluded
    
    if query:
        where_clauses.append("(title LIKE ? OR url LIKE ?)")
        params.extend([f"%{query}%", f"%{query}%"])
    if domain:
        where_clauses.append("domain = ?")
        params.append(domain)
        
    where_str = " WHERE " + " AND ".join(where_clauses)
    
    cursor.execute(f"SELECT COUNT(*) FROM browser_history {where_str};", params)
    total = cursor.fetchone()[0]
    
    cursor.execute(f"""
    SELECT id, url, title, visited_at, browser, domain, favicon_url 
    FROM browser_history 
    {where_str} 
    ORDER BY visited_at DESC 
    LIMIT ? OFFSET ?;
    """, params + [limit, offset])
    rows = cursor.fetchall()
    
    history_list = []
    for r in rows:
        history_list.append({
            "id": r['id'],
            "url": r['url'],
            "title": r['title'],
            "visited_at": r['visited_at'],
            "browser": r['browser'],
            "domain": r['domain'],
            "favicon_url": r['favicon_url']
        })
        
    conn.close()
    return {
        "total": total,
        "page": page,
        "limit": limit,
        "history": history_list
    }

@app.post("/api/search")
def run_semantic_qa(request: SearchRequest):
    """Semantic vector query and natural language Ollama synthesis."""
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty.")
        
    # 1. Search Files & browser history
    search_hits = search_files_and_history(request.query, request.filters)
    
    # 2. Synthesis using local Ollama
    result = generate_local_qna(request.query, search_hits, request.session_id)
    return result

@app.get("/api/chat/sessions")
def get_chat_sessions():
    """Lists saved chat sessions."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, title, created_at, length(messages) as m_length FROM chat_sessions ORDER BY created_at DESC;")
    rows = cursor.fetchall()
    conn.close()
    
    sessions = []
    for r in rows:
        sessions.append({
            "id": r['id'],
            "title": r['title'],
            "created_at": r['created_at'],
            "message_count": int(r['m_length'] / 100) # heuristic count
        })
    return sessions

@app.get("/api/chat/sessions/{session_id}")
def get_chat_messages(session_id: str):
    """Retrieves full chat message log for a session."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM chat_sessions WHERE id = ?;", (session_id,))
    row = cursor.fetchone()
    conn.close()
    
    if not row:
        raise HTTPException(status_code=404, detail="Chat session not found.")
        
    return {
        "id": row['id'],
        "title": row['title'],
        "created_at": row['created_at'],
        "messages": json.loads(row['messages'] or "[]")
    }

@app.delete("/api/chat/sessions/{session_id}")
def delete_chat_session(session_id: str):
    """Permanently deletes a chat session."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM chat_sessions WHERE id = ?;", (session_id,))
    conn.commit()
    conn.close()
    return {"status": "success", "message": "Chat session deleted successfully."}

@app.get("/api/settings")
def get_settings():
    """Retrieves local configuration settings."""
    return config.load_config()

@app.put("/api/settings")
def update_settings(request: ConfigUpdateRequest):
    """Updates user configurations."""
    current_config = config.load_config()
    
    restart_watcher = False
    
    if request.watched_folders is not None:
        current_config["watched_folders"] = request.watched_folders
        restart_watcher = True
        
    if request.selected_model is not None:
        current_config["selected_model"] = request.selected_model
        
    if request.indexing_paused is not None:
        current_config["indexing_paused"] = request.indexing_paused
        config.INDEXING_PAUSED = request.indexing_paused
        
    config.save_config(current_config)
    
    if restart_watcher:
        watcher_manager.restart()
        
    return current_config

@app.post("/api/indexing/pause")
def pause_indexing():
    """Pauses files monitoring and parsing queues."""
    update_setting("indexing_paused", True)
    config.INDEXING_PAUSED = True
    return {"status": "success", "message": "Indexing has been paused."}

@app.post("/api/indexing/resume")
def resume_indexing():
    """Resumes files crawling."""
    update_setting("indexing_paused", False)
    config.INDEXING_PAUSED = False
    return {"status": "success", "message": "Indexing has been resumed."}

@app.post("/api/forget/last-hour")
def forget_last_hour():
    """
    Purges indexed documents and browser visits from the last 60 minutes.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # 1. Find file entries indexed in last 1 hour
    # We use ISO comparison (indexed_at >= time('now', '-1 hour') in local relative)
    # To be extremely safe, we do it in python relative
    one_hour_ago = datetime.fromtimestamp(time.time() - 3600).isoformat()
    
    cursor.execute("SELECT id, filepath, chroma_ids FROM files WHERE indexed_at >= ?;", (one_hour_ago,))
    rows = cursor.fetchall()
    
    deleted_files = 0
    for r in rows:
        fid = r['id']
        filepath = r['filepath']
        try:
            chroma_ids = json.loads(r['chroma_ids'] or "[]")
            for c_id in chroma_ids:
                delete_embedding(c_id)
        except Exception as e:
            print(f"Error forgetting embeddings: {e}")
            
        cursor.execute("DELETE FROM files WHERE id = ?;", (fid,))
        deleted_files += 1
        print(f"Forced forgot file: {filepath}")
        
    # 2. Delete browser history
    cursor.execute("SELECT COUNT(*) FROM browser_history WHERE visited_at >= ?;", (one_hour_ago,))
    deleted_history = cursor.fetchone()[0]
    cursor.execute("DELETE FROM browser_history WHERE visited_at >= ?;", (one_hour_ago,))
    
    conn.commit()
    conn.close()
    
    total = deleted_files + deleted_history
    print(f"Forgot Last Hour: Erased {total} total records ({deleted_files} files, {deleted_history} URLs).")
    return {"status": "success", "forgotten_count": total}

@app.post("/api/startup/enable")
def enable_startup():
    """Registers app in startup."""
    success = register_startup()
    if success:
        return {"status": "success", "message": "Auto-start on login enabled."}
    raise HTTPException(status_code=500, detail="Failed to enable autostart.")

@app.post("/api/startup/disable")
def disable_startup():
    """Deregisters app from startup."""
    success = unregister_startup()
    if success:
        return {"status": "success", "message": "Auto-start on login disabled."}
    raise HTTPException(status_code=500, detail="Failed to disable autostart.")

@app.get("/api/ollama/status")
def get_ollama_status():
    """Diagnoses local Ollama service connection state and lists model tags."""
    import urllib.request
    try:
        req = urllib.request.Request("http://localhost:11434/api/tags")
        with urllib.request.urlopen(req, timeout=2.0) as r:
            if r.status == 200:
                data = json.loads(r.read().decode())
                models = [m.get("name") for m in data.get("models", [])]
                return {
                    "running": True,
                    "models": models,
                    "default_model": get_setting("selected_model", "llama3.2")
                }
    except Exception as e:
        print(f"Ollama diagnosis failed: {e}")
        
    return {
        "running": False,
        "models": [],
        "default_model": get_setting("selected_model", "llama3.2")
    }

@app.post("/api/ollama/pull")
def pull_ollama_model(model: str = Query(..., description="Model name to download")):
    """Tells Ollama to pull a model asynchronously."""
    try:
        def stream_pull():
            import json
            import urllib.request
            try:
                url = "http://localhost:11434/api/pull"
                data = json.dumps({"name": model, "stream": True}).encode()
                req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
                
                with urllib.request.urlopen(req, timeout=120.0) as r:
                    for line in r:
                        line_str = line.decode('utf-8').strip()
                        if line_str:
                            # Forward Ollama's stream directly to client
                            yield f"data: {line_str}\n\n"
            except Exception as stream_err:
                yield f"data: {{\"error\": \"{str(stream_err)}\"}}\n\n"
                
        return StreamingResponse(stream_pull(), media_type="text/event-stream")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/export")
def export_database():
    """Exports SQLite rows (excluding vector blobs/embeddings) as a JSON backup."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Files (excluding chroma_ids for privacy/simplicity)
        cursor.execute("SELECT id, filepath, filename, extension, filetype, size_bytes, created_at, modified_at, indexed_at, preview_text, tags, collection_id FROM files;")
        files_rows = cursor.fetchall()
        files = [dict(r) for r in files_rows]
        
        # Browser History
        cursor.execute("SELECT id, url, title, visited_at, browser, domain, favicon_url FROM browser_history;")
        history_rows = cursor.fetchall()
        history = [dict(r) for r in history_rows]
        
        # Collections
        cursor.execute("SELECT * FROM collections;")
        collections_rows = cursor.fetchall()
        collections = [dict(r) for r in collections_rows]
        
        conn.close()
        
        # Build Export Payload
        export_payload = {
            "exported_at": datetime.now().isoformat(),
            "files": files,
            "browser_history": history,
            "collections": collections,
            "settings": {
                "watched_folders": get_setting("watched_folders", []),
                "selected_model": get_setting("selected_model", "llama3.2"),
                "indexing_paused": get_setting("indexing_paused", False)
            }
        }
        
        return export_payload
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/spotlight/open")
async def spotlight_trigger_open():
    """Spotlight overlay trigger called by keyboard tray daemon thread."""
    payload = {"event": "spotlight_open"}
    await broadcast_websocket_message(payload)
    return {"status": "success", "message": "Spotlight signal broad-casted."}

@app.post("/api/reindex")
def trigger_manual_reindex(background_tasks: BackgroundTasks):
    """Runs a recursive check over all watched folders and indexes new documents."""
    folders = get_setting("watched_folders", [])
    if not folders:
        return {"status": "ignored", "message": "No watched folders configured."}
        
    def reindex_job():
        count = 0
        for folder in folders:
            if not os.path.exists(folder):
                continue
            for root, _, files in os.walk(folder):
                for f in files:
                    # check if indexing was paused mid-crawl
                    if config.INDEXING_PAUSED or get_setting("indexing_paused", False):
                        print("Manual Crawl: Indexing paused. Halting.")
                        return
                    full_path = os.path.join(root, f)
                    try:
                        index_file(full_path)
                        count += 1
                    except Exception as err:
                        print(f"Reindex error on {full_path}: {err}")
                        
        print(f"Manual crawl finished. Indexed {count} total files.")
        send_os_notification("Second Brain", f"Manual indexing complete! Crawled {count} files.")
        
    background_tasks.add_task(reindex_job)
    return {"status": "success", "message": "Manual reindexing triggered in background."}

@app.post("/api/wipe")
def wipe_all_data():
    """Wipes SQLite database and vector embeddings permanently."""
    # 1. Wipe embeddings
    wipe_all_embeddings()
    
    # 2. Wipe SQLite rows
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM files;")
    cursor.execute("DELETE FROM browser_history;")
    cursor.execute("DELETE FROM chat_sessions;")
    cursor.execute("DELETE FROM exclusions;")
    # Reset config to defaults
    conn.commit()
    conn.close()
    
    # Reset JSON config
    config.save_config(config.DEFAULT_CONFIG)
    config.INDEXING_PAUSED = False
    
    # Restart Watcher
    watcher_manager.restart()
    
    print("Database Wiped: All indexing logs, histories, and chats have been erased.")
    return {"status": "success", "message": "All databases successfully wiped and reset."}

# --- WEBSOCKET CHANNELS ---

@app.websocket("/api/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    websocket_clients.append(websocket)
    print(f"WebSocket: Client connected. Active count: {len(websocket_clients)}")
    try:
        while True:
            # Keep socket alive. Expecting ping or commands
            data = await websocket.receive_text()
            # Echo back as keepalive ping
            await websocket.send_text(f"pong: {data}")
    except WebSocketDisconnect:
        if websocket in websocket_clients:
            websocket_clients.remove(websocket)
        print(f"WebSocket: Client disconnected. Active count: {len(websocket_clients)}")
    except Exception as e:
        print(f"WebSocket Error: {e}")
        if websocket in websocket_clients:
            websocket_clients.remove(websocket)

# --- FRONTEND ROUTE ASSET BINDINGS ---

@app.get("/")
def get_frontend_index():
    """Serves the highly polished single-file React web dashboard."""
    frontend_dir = Path(__file__).resolve().parent.parent / "frontend"
    index_path = frontend_dir / "index.html"
    if not index_path.exists():
        # Failsafe return simple message if index.html is still being drafted
        return JSONResponse({"status": "error", "message": "Frontend index.html file not created yet."})
    return FileResponse(index_path)

@app.get("/{rest_path:path}")
def catch_all_frontend_routes(rest_path: str):
    """Ensures page refreshes inside React Router routes serve index.html (SPA routing)."""
    frontend_dir = Path(__file__).resolve().parent.parent / "frontend"
    # Serve from frontend folder if it represents an existing file
    file_path = frontend_dir / rest_path
    if file_path.exists() and file_path.is_file():
         return FileResponse(file_path)
         
    # Fallback to index.html for SPA router (excluding /api routes)
    if rest_path.startswith("api/") or rest_path.startswith("api"):
        raise HTTPException(status_code=404, detail="API route not found.")
        
    index_path = frontend_dir / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    raise HTTPException(status_code=404, detail="Resource not found.")

def start_backend_server():
    """Initializes and runs the uvicorn web server."""
    print("FastAPI: Starting server on http://localhost:8000")
    uvicorn.run(app, host="127.0.0.1", port=8000, ws_max_size=16777216)

if __name__ == "__main__":
    start_backend_server()
