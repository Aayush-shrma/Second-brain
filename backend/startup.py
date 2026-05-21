import os
import sys
from pathlib import Path

def get_startup_paths():
    """
    Returns the platform-specific directory and file path to register startup scripts.
    """
    home = os.path.expanduser("~")
    
    if os.name == "nt": # Windows
        app_data = os.environ.get("APPDATA", "")
        startup_dir = Path(app_data) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
        file_path = startup_dir / "SecondBrain.bat"
        return "windows", startup_dir, file_path
        
    elif sys.platform == "darwin": # macOS
        startup_dir = Path(home) / "Library" / "LaunchAgents"
        file_path = startup_dir / "com.secondbrain.app.plist"
        return "macos", startup_dir, file_path
        
    else: # Linux
        startup_dir = Path(home) / ".config" / "autostart"
        file_path = startup_dir / "secondbrain.desktop"
        return "linux", startup_dir, file_path

def register_startup():
    """
    Registers the application to auto-start upon user login.
    """
    platform, startup_dir, file_path = get_startup_paths()
    os.makedirs(startup_dir, exist_ok=True)
    
    # Path to main.py
    backend_main = Path(__file__).resolve().parent / "main.py"
    python_exe = sys.executable
    
    try:
        if platform == "windows":
            # Write a detached batch command using pythonw (no-window execution)
            # Find pythonw.exe in same folder as python.exe
            pythonw_exe = python_exe.replace("python.exe", "pythonw.exe")
            if not os.path.exists(pythonw_exe):
                pythonw_exe = python_exe # fallback
                
            content = f'@echo off\nstart "" /B "{pythonw_exe}" "{backend_main}"\n'
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(content)
            print(f"Startup: Registered Windows startup BAT -> {file_path}")
            return True
            
        elif platform == "macos":
            # Write LaunchAgent plist
            plist_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.secondbrain.app</string>
    <key>ProgramArguments</key>
    <array>
        <string>{python_exe}</string>
        <string>{backend_main}</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <false/>
</dict>
</plist>
"""
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(plist_content)
            print(f"Startup: Registered macOS LaunchAgent plist -> {file_path}")
            return True
            
        elif platform == "linux":
            # Write .desktop file
            desktop_content = f"""[Desktop Entry]
Type=Application
Version=1.0
Name=Second Brain
Comment=Universal local memory daemon for PC
Exec={python_exe} {backend_main}
StartupNotify=false
Terminal=false
"""
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(desktop_content)
            print(f"Startup: Registered Linux .desktop autostart -> {file_path}")
            return True
            
    except Exception as e:
        print(f"Startup: Failed to register startup script ({e})")
        
    return False

def unregister_startup():
    """
    Removes auto-start registration.
    """
    _, _, file_path = get_startup_paths()
    if file_path.exists():
        try:
            os.remove(file_path)
            print(f"Startup: Removed autostart entry -> {file_path}")
            return True
        except Exception as e:
            print(f"Startup: Failed to delete autostart entry ({e})")
    return False
