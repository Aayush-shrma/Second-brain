import os
import sys
import time
import threading
import webbrowser
import requests

from backend.config import get_setting, update_setting
import backend.config as config
from backend.sqlite_db import get_db_connection

# Gracefully import pystray, PIL, plyer, and keyboard
PYSSTRAY_AVAILABLE = False
KEYBOARD_AVAILABLE = False
PLYER_AVAILABLE = False

try:
    from PIL import Image, ImageDraw
    import pystray
    PYSSTRAY_AVAILABLE = True
except Exception as e:
    print(f"System Tray: pystray or PIL not available ({e}). Headless daemon mode.")

try:
    import keyboard
    KEYBOARD_AVAILABLE = True
except Exception as e:
    print(f"System Tray: keyboard hotkey library not available ({e}). Global hotkeys disabled.")

try:
    from plyer import notification
    PLYER_AVAILABLE = True
except Exception as e:
    print(f"System Tray: plyer OS notification library not available ({e}). Notifications disabled.")


# Global reference to tray
TRAY_ICON = None

def create_tray_image():
    """Generates a dynamic 64x64 PIL Image of a purple brain/circle for the tray."""
    try:
        # Create a purple gradient badge
        image = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        # Outer circle - obsidian/violet theme
        draw.ellipse((4, 4, 60, 60), fill=(26, 26, 38, 255), outline=(108, 99, 255, 255), width=4)
        # Inner accent circle
        draw.ellipse((16, 16, 48, 48), fill=(108, 99, 255, 255))
        # Cyan micro-point representing indexing activity
        if not (config.INDEXING_PAUSED or get_setting("indexing_paused", False)):
            draw.ellipse((28, 28, 36, 36), fill=(0, 217, 255, 255))
        return image
    except Exception:
        # Failsafe flat image
        return Image.new('RGB', (64, 64), (108, 99, 255))

def send_os_notification(title, message):
    """Sends a native desktop notification."""
    if PLYER_AVAILABLE:
        try:
            notification.notify(
                title=title,
                message=message,
                app_name="Second Brain",
                timeout=5
            )
        except Exception as e:
            print(f"Notification Error: {e}")
    else:
        print(f"Notification (Headless): [{title}] - {message}")

def forget_last_hour_action():
    """
    Executes 'Forget Last Hour' operations and notifies the user.
    """
    try:
        response = requests.post("http://localhost:8000/api/forget/last-hour", timeout=5)
        if response.status_code == 200:
            count = response.json().get("forgotten_count", 0)
            send_os_notification(
                "Second Brain", 
                f"Forgot {count} items from the last hour."
            )
        else:
            send_os_notification("Second Brain", "Failed to forget last hour items.")
    except Exception as e:
        print(f"Tray Action: Forget last hour failed: {e}")
        # Try direct database manipulation if web server isn't running yet
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            now = datetime.now()
            # find records
            cursor.execute("SELECT id FROM files WHERE indexed_at >= datetime('now', '-1 hour');")
            rows = cursor.fetchall()
            deleted = len(rows)
            for row in rows:
                fid = row['id']
                cursor.execute("DELETE FROM files WHERE id = ?;", (fid,))
            cursor.execute("DELETE FROM browser_history WHERE visited_at >= datetime('now', '-1 hour');")
            conn.commit()
            conn.close()
            send_os_notification("Second Brain", f"Forgot {deleted} items directly from DB.")
        except Exception as direct_err:
            print(f"Direct Database purge failed: {direct_err}")

def toggle_indexing():
    """Toggles indexing pause states and updates the tray menu checkbox."""
    is_paused = config.INDEXING_PAUSED or get_setting("indexing_paused", False)
    new_state = not is_paused
    
    update_setting("indexing_paused", new_state)
    config.INDEXING_PAUSED = new_state
    
    status_str = "Indexing Paused" if new_state else "Indexing Resumed"
    print(f"System Tray: {status_str}")
    
    if TRAY_ICON:
        TRAY_ICON.icon = create_tray_image()
        
    send_os_notification("Second Brain", status_str)

def quit_app():
    """Cleans up listeners and shuts down the Python process."""
    if TRAY_ICON:
        TRAY_ICON.stop()
    print("Second Brain background daemon shutting down.")
    os._exit(0)

def register_hotkey_listener():
    """
    Registers the system-wide global hotkey to show the spotlight search.
    CTRL+SHIFT+SPACE (Windows/Linux) and CMD+SHIFT+SPACE (macOS)
    """
    if not KEYBOARD_AVAILABLE:
        return
        
    hotkey = "ctrl+shift+space" if os.name == "nt" else "command+shift+space"
    
    def on_hotkey_pressed():
        print(f"Hotkey: Global shortcut '{hotkey}' detected! Triggering window focus...")
        try:
            # Emit signal via local API endpoint
            requests.post("http://localhost:8000/api/spotlight/open", json={}, timeout=2)
        except Exception as e:
            print(f"Hotkey: Failed to send spotlight signal to local API ({e})")
            
    try:
        keyboard.add_hotkey(hotkey, on_hotkey_pressed)
        print(f"Hotkey: Global listener active on '{hotkey}'")
    except Exception as e:
        print(f"Hotkey: Error registering hotkey handler: {e}")

def open_app_window(path=""):
    """
    Launches the frontend in borderless App Mode using the system browser.
    """
    url = "http://localhost:8000" + path
    try:
        import subprocess
        if sys.platform == "win32":
            subprocess.Popen(["cmd", "/c", f"start msedge --app={url}"], shell=True)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-a", "Google Chrome", "--args", f"--app={url}"])
        else:
            try:
                subprocess.Popen(["google-chrome", f"--app={url}"])
            except Exception:
                subprocess.Popen(["chromium-browser", f"--app={url}"])
    except Exception as e:
        print(f"Failed to open in app mode: {e}, falling back to default browser.")
        webbrowser.open(url)

def run_tray_icon():
    """Starts the pystray blocking loop in the current thread."""
    global TRAY_ICON
    if not PYSSTRAY_AVAILABLE:
        return
        
    menu = pystray.Menu(
        pystray.MenuItem("Open Second Brain", lambda: open_app_window()),
        pystray.MenuItem("Pause Indexing", toggle_indexing, checked=lambda item: config.INDEXING_PAUSED or get_setting("indexing_paused", False)),
        pystray.MenuItem("Forget Last Hour", forget_last_hour_action),
        pystray.MenuItem("Settings", lambda: open_app_window("#/settings")),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", quit_app)
    )
    
    TRAY_ICON = pystray.Icon(
        "second_brain",
        create_tray_image(),
        "Second Brain",
        menu
    )
    
    TRAY_ICON.run()

def start_tray_daemon():
    """Spawns the tray icon and hotkey threads in non-blocking daemon modes."""
    # 1. Hotkey Thread
    hotkey_thread = threading.Thread(target=register_hotkey_listener, daemon=True)
    hotkey_thread.start()
    
    # 2. System Tray Thread (must be thread-safe)
    if PYSSTRAY_AVAILABLE:
        tray_thread = threading.Thread(target=run_tray_icon, daemon=True)
        tray_thread.start()
        print("System Tray: Spawned background system tray thread.")
    else:
        print("System Tray: Running in headless background daemon mode.")
