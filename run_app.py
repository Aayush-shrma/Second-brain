import os
import sys
import time
import subprocess
import urllib.request
import json

PORT = 8000
URL = f"http://localhost:{PORT}"

def is_backend_running():
    """Checks if the FastAPI server is already running."""
    try:
        req = urllib.request.Request(f"{URL}/api/status")
        with urllib.request.urlopen(req, timeout=1.0) as response:
            return response.status == 200
    except Exception:
        return False

def start_backend():
    """Starts the FastAPI backend silently in the background."""
    print("Starting Second Brain backend daemon...")
    
    # Path to main.py
    current_dir = os.path.dirname(os.path.abspath(__file__))
    backend_main = os.path.join(current_dir, "backend", "main.py")
    
    python_exe = sys.executable
    
    if os.name == "nt":
        # Windows: Use pythonw.exe to run without a command window if available
        pythonw_exe = python_exe.replace("python.exe", "pythonw.exe")
        if not os.path.exists(pythonw_exe):
            pythonw_exe = python_exe
            
        # Spawn detached background process
        # DETACHED_PROCESS creation flag = 0x00000008
        subprocess.Popen(
            [pythonw_exe, "-m", "backend.main"],
            cwd=current_dir,
            creationflags=0x00000008,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
    else:
        # macOS / Linux: Spawn detached background process
        subprocess.Popen(
            [python_exe, "-m", "backend.main"],
            cwd=current_dir,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True
        )

def open_app_window():
    """Opens the application in borderless browser App Mode."""
    print("Opening Second Brain native window...")
    try:
        if sys.platform == "win32":
            # Microsoft Edge App Mode
            subprocess.Popen(["cmd", "/c", f"start msedge --app={URL}"], shell=True)
        elif sys.platform == "darwin":
            # macOS Chrome App Mode
            subprocess.Popen(["open", "-a", "Google Chrome", "--args", f"--app={URL}"])
        else:
            # Linux Chrome/Chromium App Mode
            try:
                subprocess.Popen(["google-chrome", f"--app={URL}"])
            except Exception:
                subprocess.Popen(["chromium-browser", f"--app={URL}"])
    except Exception as e:
        print(f"Error opening in App Mode: {e}")
        # Fallback to standard web browser open
        import webbrowser
        webbrowser.open(URL)

def main():
    if not is_backend_running():
        start_backend()
        # Wait for the backend to start up
        for _ in range(15):
            time.sleep(0.3)
            if is_backend_running():
                print("Backend started successfully!")
                break
    else:
        print("Backend is already running.")
        
    open_app_window()

if __name__ == "__main__":
    main()
