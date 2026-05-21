import json
import uuid
import numpy as np
from datetime import datetime
import ollama

from backend.config import get_setting
from backend.sqlite_db import get_db_connection
from backend.embedder import embed_text
from backend.vector_db import query_embeddings

def search_files_and_history(query, filters=None):
    """
    Core search engine. Employs:
    1. Vector search in local vector DB
    2. SQLite keyword match fallback
    3. Merges, re-ranks by similarity and recency, and outputs top matches.
    """
    if filters is None:
        filters = {}
        
    query_vector = embed_text(query)
    
    # 1. Semantic search
    semantic_results = query_embeddings(query_vector, n_results=30)
    
    # Map raw vector IDs back to records in SQLite
    conn = get_db_connection()
    cursor = conn.cursor()
    
    merged_results = {}
    
    # Process semantic hits
    for hit in semantic_results:
        metadata = hit.get("metadata", {})
        filepath = metadata.get("file_path")
        similarity = hit.get("similarity", 0.5)
        
        if not filepath:
            continue
            
        # Check filters (by filetype)
        ft_filter = filters.get("filetype")
        if ft_filter and metadata.get("file_type") != ft_filter:
            continue
            
        if metadata.get("file_type") == "web":
            # Semantic search hit is a browser history URL
            cursor.execute("SELECT id, url, title, visited_at, browser, domain FROM browser_history WHERE url = ?;", (filepath,))
            row = cursor.fetchone()
            if row:
                try:
                    visited_dt = datetime.fromisoformat(row['visited_at'])
                    days_diff = (datetime.now() - visited_dt).days
                    recency_weight = max(0.0, 1.0 - (days_diff / 30.0))
                except Exception:
                    recency_weight = 0.5
                score = similarity * 0.85 + recency_weight * 0.15
                
                if filepath not in merged_results or merged_results[filepath]["score"] < score:
                    merged_results[filepath] = {
                        "id": row['id'],
                        "name": row['title'],
                        "path": row['url'],
                        "type": "web",
                        "size": 0,
                        "timestamp": row['visited_at'],
                        "preview": f"Browser: {row['browser']} - Domain: {row['domain']}",
                        "tags": [row['browser']],
                        "score": score,
                        "source": "semantic"
                    }
        else:
            # Semantic search hit is a file
            cursor.execute("SELECT id, filename, filepath, filetype, size_bytes, indexed_at, preview_text, tags FROM files WHERE filepath = ?;", (filepath,))
            row = cursor.fetchone()
            
            if row:
                # Re-rank weight: score = similarity_score * 0.8 + recency_weight * 0.2
                # Calculate recency weight (newer files get higher weight)
                try:
                    indexed_dt = datetime.fromisoformat(row['indexed_at'])
                    days_diff = (datetime.now() - indexed_dt).days
                    recency_weight = max(0.0, 1.0 - (days_diff / 30.0)) # max 1.0, decays over 30 days
                except Exception:
                    recency_weight = 0.5
                    
                score = similarity * 0.85 + recency_weight * 0.15
                
                if filepath not in merged_results or merged_results[filepath]["score"] < score:
                    merged_results[filepath] = {
                        "id": row['id'],
                        "name": row['filename'],
                        "path": row['filepath'],
                        "type": row['filetype'],
                        "size": row['size_bytes'],
                        "timestamp": row['indexed_at'],
                        "preview": row['preview_text'],
                        "tags": json.loads(row['tags'] or "[]"),
                        "score": score,
                        "source": "semantic"
                    }
                
    # 2. SQLite FTS / Keyword Search Fallback (Files)
    # Search filenames or text preview
    kw = f"%{query}%"
    cursor.execute("""
    SELECT id, filename, filepath, filetype, size_bytes, indexed_at, preview_text, tags 
    FROM files 
    WHERE filename LIKE ? OR preview_text LIKE ? OR filepath LIKE ?
    LIMIT 20;
    """, (kw, kw, kw))
    
    for row in cursor.fetchall():
        filepath = row['filepath']
        # If not already present, add with a fixed low-similarity FTS score (0.45)
        if filepath not in merged_results:
            merged_results[filepath] = {
                "id": row['id'],
                "name": row['filename'],
                "path": row['filepath'],
                "type": row['filetype'],
                "size": row['size_bytes'],
                "timestamp": row['indexed_at'],
                "preview": row['preview_text'],
                "tags": json.loads(row['tags'] or "[]"),
                "score": 0.45,
                "source": "keyword"
            }
            
    # 3. SQLite FTS / Keyword Search Fallback (Browser History)
    cursor.execute("""
    SELECT id, url, title, visited_at, browser, domain, favicon_url 
    FROM browser_history 
    WHERE title LIKE ? OR url LIKE ? OR domain LIKE ?
    LIMIT 20;
    """, (kw, kw, kw))
    
    for row in cursor.fetchall():
        url = row['url']
        # Make a pseudo-key for paths to prevent duplicate entries
        if url not in merged_results:
            merged_results[url] = {
                "id": row['id'],
                "name": row['title'],
                "path": url,
                "type": "web",
                "size": 0,
                "timestamp": row['visited_at'],
                "preview": f"Browser: {row['browser']} - Domain: {row['domain']}",
                "tags": [row['browser']],
                "score": 0.4,
                "source": "keyword"
            }
            
    conn.close()
    
    # Sort merged results by relevance score descending
    sorted_results = list(merged_results.values())
    sorted_results.sort(key=lambda x: x["score"], reverse=True)
    return sorted_results

def generate_local_qna(query, search_hits, session_id=None):
    """
    Takes a list of search hits, builds context, queries local Ollama,
    and returns a synthesized answer with chat log persistence.
    """
    selected_model = get_setting("selected_model", "llama3.2")
    
    # 1. Build Context
    context_chunks = []
    sources = []
    
    # Select top 7 search hits for context (including both files and web history)
    top_hits = search_hits[:7]
    for hit in top_hits:
        if hit["type"] == "web":
            context_chunks.append(f"Visited Web Page: {hit['name']} ({hit['path']})\nDetails: {hit['preview']}")
        else:
            context_chunks.append(f"Source file: {hit['name']} ({hit['path']})\nIndexed Content: {hit['preview']}")
        sources.append({
            "id": hit["id"],
            "name": hit["name"],
            "path": hit["path"],
            "type": hit["type"]
        })
        
    context_str = "\n\n---\n\n".join(context_chunks)
    
    system_prompt = f"""
You are "Second Brain", a personal offline AI assistant with access to the user's indexed files and browser history.
Answer questions about their files, summarize documents, and help them find things using only the provided context.

Rules:
1. Ground your answer in the provided file context. If the answer cannot be found in the context, say: "I couldn't find details on that in your indexed files, but based on what I know..." and give a helpful general answer.
2. Be concise, helpful, and cite the file names you referenced.
3. NEVER make up files that don't exist.
4. All data and queries run locally.

Indexed File Context:
{context_str}
"""
    
    # 2. Database Chat History loading / persistence
    conn = get_db_connection()
    cursor = conn.cursor()
    
    chat_history = []
    
    if session_id:
        cursor.execute("SELECT messages FROM chat_sessions WHERE id = ?;", (session_id,))
        row = cursor.fetchone()
        if row:
            try:
                chat_history = json.loads(row['messages'] or "[]")
            except Exception:
                chat_history = []
    else:
        # Create fresh session
        session_id = str(uuid.uuid4())
        title = query[:40] + ("..." if len(query) > 40 else "")
        cursor.execute(
            "INSERT INTO chat_sessions (id, created_at, title, messages) VALUES (?, ?, ?, ?);",
            (session_id, datetime.now().isoformat(), title, json.dumps([]))
        )
        conn.commit()
        
    # Append fresh query to history
    chat_history.append({"role": "user", "content": query})
    
    # Cap history to the last 20 messages for context speed
    capped_history = chat_history[-20:]
    
    # Inject system prompt at start of conversation
    messages = [{"role": "system", "content": system_prompt}] + capped_history
    
    # 3. Query Ollama
    try:
        response = ollama.chat(
            model=selected_model,
            messages=messages
        )
        answer = response['message']['content'].strip()
    except Exception as e:
        print(f"Ollama Q&A synthesis error: {e}")
        answer = f"Error communicating with local AI model '{selected_model}'. Please verify Ollama is running (`ollama run {selected_model}`).\n\nFallback Search Results below."
        
    # Append response to history and save back
    chat_history.append({"role": "assistant", "content": answer})
    
    cursor.execute(
        "UPDATE chat_sessions SET messages = ? WHERE id = ?;",
        (json.dumps(chat_history), session_id)
    )
    conn.commit()
    conn.close()
    
    return {
        "session_id": session_id,
        "ai_answer": answer,
        "sources": sources,
        "results": search_hits
    }
