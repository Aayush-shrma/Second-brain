import os
import shutil
import sqlite3
import tempfile
import uuid
import glob
from datetime import datetime
from pathlib import Path

from backend.sqlite_db import get_db_connection

def get_browser_history_paths():
    """
    Returns a dictionary of browser history file paths depending on the OS.
    """
    paths = []
    
    if os.name == "nt": # Windows
        user_profile = os.environ.get("USERPROFILE", "")
        app_data_local = os.environ.get("LOCALAPPDATA", "")
        app_data_roaming = os.environ.get("APPDATA", "")
        
        # Chrome
        chrome_path = os.path.join(app_data_local, "Google", "Chrome", "User Data", "Default", "History")
        paths.append(("Chrome", chrome_path))
        # Support Chrome profiles
        chrome_profiles = glob.glob(os.path.join(app_data_local, "Google", "Chrome", "User Data", "Profile *", "History"))
        for p in chrome_profiles:
            paths.append(("Chrome", p))
            
        # Edge
        edge_path = os.path.join(app_data_local, "Microsoft", "Edge", "User Data", "Default", "History")
        paths.append(("Edge", edge_path))
        edge_profiles = glob.glob(os.path.join(app_data_local, "Microsoft", "Edge", "User Data", "Profile *", "History"))
        for p in edge_profiles:
            paths.append(("Edge", p))
            
        # Brave
        brave_path = os.path.join(app_data_local, "BraveSoftware", "Brave-Browser", "User Data", "Default", "History")
        paths.append(("Brave", brave_path))
        brave_profiles = glob.glob(os.path.join(app_data_local, "BraveSoftware", "Brave-Browser", "User Data", "Profile *", "History"))
        for p in brave_profiles:
            paths.append(("Brave", p))
            
        # Firefox (Multiple profiles)
        firefox_profiles = glob.glob(os.path.join(app_data_roaming, "Mozilla", "Firefox", "Profiles", "*", "places.sqlite"))
        for p in firefox_profiles:
            paths.append(("Firefox", p))
            
    else: # macOS / Linux
        home = os.path.expanduser("~")
        # Chrome
        paths.append(("Chrome", os.path.join(home, "Library", "Application Support", "Google", "Chrome", "Default", "History")))
        chrome_profiles = glob.glob(os.path.join(home, "Library", "Application Support", "Google", "Chrome", "Profile *", "History"))
        for p in chrome_profiles:
            paths.append(("Chrome", p))
            
        # Edge
        paths.append(("Edge", os.path.join(home, "Library", "Application Support", "Microsoft Edge", "Default", "History")))
        
        # Firefox
        firefox_profiles = glob.glob(os.path.join(home, "Library", "Application Support", "Firefox", "Profiles", "*", "places.sqlite"))
        for p in firefox_profiles:
            paths.append(("Firefox", p))
            
    return paths

def parse_chromium_history(db_path, browser_name, app_db_conn):
    """
    Parses chromium history (Chrome, Edge, Brave) and imports records into app SQLite.
    """
    # Exclude Guest or Incognito folders
    if "Guest" in db_path or "Incognito" in db_path:
        print(f"Browser Sync: Skipping Guest/Incognito profile path: {db_path}")
        return 0
        
    temp_fd, temp_path = tempfile.mkstemp()
    os.close(temp_fd)
    
    try:
        shutil.copy2(db_path, temp_path)
        conn = sqlite3.connect(temp_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        # Chromium history structure: urls and visits tables
        # Filter transition bitmask has CHAIN_START (0x10000000)
        query = """
        SELECT urls.id, urls.url, urls.title, visits.visit_time, visits.transition
        FROM urls 
        JOIN visits ON urls.id = visits.url
        ORDER BY visits.visit_time DESC
        LIMIT 500;
        """
        cursor.execute(query)
        rows = cursor.fetchall()
        
        app_cursor = app_db_conn.cursor()
        imported = 0
        
        for row in rows:
            url = row['url']
            title = row['title']
            transition = row['transition'] or 0
            visit_time_epoch = row['visit_time']
            
            # Transition check for CHAIN_START (0x10000000) -> private/incognito
            if transition & 0x10000000:
                continue
                
            # General filters
            if not title or not title.strip():
                continue
            if url.startswith("chrome://") or url.startswith("about:") or url.startswith("edge://"):
                continue
                
            # Convert Webkit Epoch time to ISO DATETIME
            # Webkit epoch starts Jan 1 1601 in microseconds.
            try:
                visit_seconds = (visit_time_epoch / 1000000.0) - 11644473600.0
                visited_at = datetime.fromtimestamp(visit_seconds).isoformat()
            except Exception:
                visited_at = datetime.now().isoformat()
                
            # Determine domain
            from urllib.parse import urlparse
            parsed = urlparse(url)
            domain = parsed.netloc
            
            # Skip financial/health domains
            exclude_keywords = ["bank", "paypal", "stripe", "venmo", "cashapp", "chase", "wellsFargo", "fidelity", "health", "medical", "insurance"]
            is_excluded = 0
            for kw in exclude_keywords:
                if kw in domain.lower() or kw in url.lower():
                    is_excluded = 1
                    break
                    
            record_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{url}_{visit_time_epoch}"))
            
            app_cursor.execute("""
            INSERT OR IGNORE INTO browser_history (
                id, url, title, visited_at, browser, domain, favicon_url, is_excluded
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """, (
                record_id, url, title, visited_at, browser_name, domain, 
                f"https://www.google.com/s2/favicons?domain={domain}", is_excluded
            ))
            if app_cursor.rowcount > 0:
                imported += 1
                if not is_excluded:
                    try:
                        from backend.embedder import embed_text
                        from backend.vector_db import add_embedding
                        text_to_embed = f"Web Page: {title} (Domain: {domain}) - URL: {url}"
                        vector = embed_text(text_to_embed)
                        metadata = {
                            "file_path": url,
                            "file_type": "web",
                            "timestamp": visited_at
                        }
                        add_embedding(record_id, text_to_embed, vector, metadata)
                    except Exception as e:
                        print(f"Browser Sync: Semantic embedding failed for {url}: {e}")
            
        app_db_conn.commit()
        conn.close()
        return imported
    except Exception as e:
        print(f"Browser Sync: Error reading Chromium history from {db_path}: {e}")
        return 0
    finally:
        try:
            os.remove(temp_path)
        except Exception:
            pass

def parse_firefox_history(db_path, app_db_conn):
    """
    Parses Firefox places.sqlite history database.
    """
    if "private" in db_path.lower():
        print(f"Browser Sync: Skipping Firefox private profile folder: {db_path}")
        return 0
        
    temp_fd, temp_path = tempfile.mkstemp()
    os.close(temp_fd)
    
    try:
        shutil.copy2(db_path, temp_path)
        conn = sqlite3.connect(temp_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        # Firefox places history structure: moz_places and moz_historyvisits
        # moz_historyvisits: visit_type = 0 is private/excluded
        query = """
        SELECT moz_places.url, moz_places.title, moz_historyvisits.visit_date, moz_historyvisits.visit_type
        FROM moz_places
        JOIN moz_historyvisits ON moz_places.id = moz_historyvisits.place_id
        WHERE moz_historyvisits.visit_type > 0
        ORDER BY moz_historyvisits.visit_date DESC
        LIMIT 500;
        """
        cursor.execute(query)
        rows = cursor.fetchall()
        
        app_cursor = app_db_conn.cursor()
        imported = 0
        
        for row in rows:
            url = row['url']
            title = row['title']
            visit_date_epoch = row['visit_date'] # microseconds since unix epoch
            
            # General filters
            if not title or not title.strip():
                continue
            if url.startswith("about:") or url.startswith("chrome:") or url.startswith("chrome-extension:"):
                continue
                
            try:
                visited_at = datetime.fromtimestamp(visit_date_epoch / 1000000.0).isoformat()
            except Exception:
                visited_at = datetime.now().isoformat()
                
            from urllib.parse import urlparse
            parsed = urlparse(url)
            domain = parsed.netloc
            
            # Exclusions filter
            exclude_keywords = ["bank", "paypal", "stripe", "venmo", "cashapp", "chase", "wellsFargo", "fidelity", "health", "medical", "insurance"]
            is_excluded = 0
            for kw in exclude_keywords:
                if kw in domain.lower() or kw in url.lower():
                    is_excluded = 1
                    break
                    
            record_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{url}_{visit_date_epoch}"))
            
            app_cursor.execute("""
            INSERT OR IGNORE INTO browser_history (
                id, url, title, visited_at, browser, domain, favicon_url, is_excluded
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """, (
                record_id, url, title, visited_at, "Firefox", domain,
                f"https://www.google.com/s2/favicons?domain={domain}", is_excluded
            ))
            if app_cursor.rowcount > 0:
                imported += 1
                if not is_excluded:
                    try:
                        from backend.embedder import embed_text
                        from backend.vector_db import add_embedding
                        text_to_embed = f"Web Page: {title} (Domain: {domain}) - URL: {url}"
                        vector = embed_text(text_to_embed)
                        metadata = {
                            "file_path": url,
                            "file_type": "web",
                            "timestamp": visited_at
                        }
                        add_embedding(record_id, text_to_embed, vector, metadata)
                    except Exception as e:
                        print(f"Browser Sync: Semantic embedding failed for {url}: {e}")
            
        app_db_conn.commit()
        conn.close()
        return imported
    except Exception as e:
        print(f"Browser Sync: Error reading Firefox places.sqlite: {e}")
        return 0
    finally:
        try:
            os.remove(temp_path)
        except Exception:
            pass

def sync_browser_history():
    """
    Main background sync trigger that maps, reads and indexes browser histories.
    """
    paths = get_browser_history_paths()
    if not paths:
        print("Browser Sync: No browsers histories located on this machine.")
        return 0
        
    app_db_conn = get_db_connection()
    total_synced = 0
    
    for browser_name, db_path in paths:
        if not os.path.exists(db_path):
            continue
            
        print(f"Browser Sync: Reading {browser_name} history from {db_path}...")
        
        if browser_name in ["Chrome", "Edge", "Brave"]:
            count = parse_chromium_history(db_path, browser_name, app_db_conn)
            total_synced += count
        elif browser_name == "Firefox":
            count = parse_firefox_history(db_path, app_db_conn)
            total_synced += count
            
    app_db_conn.close()
    print(f"Browser Sync Completed: {total_synced} items synchronized into Second Brain.")
    return total_synced

if __name__ == "__main__":
    sync_browser_history()
