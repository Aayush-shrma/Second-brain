import os
import sys
from PIL import Image, ImageDraw

def generate_ico(icon_path):
    """Generates a high-quality multi-size ICO file for the desktop icon."""
    print("Generating custom brain icon.ico...")
    try:
        # Create a beautiful purple brain-themed icon
        image = Image.new('RGBA', (256, 256), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        # Outer thick premium circle (obsidian & violet)
        draw.ellipse((16, 16, 240, 240), fill=(26, 26, 38, 255), outline=(108, 99, 255, 255), width=12)
        # Middle soft glow circle
        draw.ellipse((48, 48, 208, 208), fill=(46, 46, 78, 128))
        # Inner accent solid purple circle
        draw.ellipse((76, 76, 180, 180), fill=(108, 99, 255, 255))
        # Cyan micro-point in the center representing active AI thoughts
        draw.ellipse((112, 112, 144, 144), fill=(0, 217, 255, 255))
        
        # Save as multi-size Windows icon
        image.save(
            icon_path, 
            format='ICO', 
            sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
        )
        print(f"Icon generated successfully at: {icon_path}")
        return True
    except Exception as e:
        print(f"Error generating icon: {e}")
        return False

def create_desktop_shortcut(icon_path):
    """Creates a Windows Desktop .lnk shortcut pointing to the Second Brain batch file."""
    print("Creating Desktop shortcut...")
    try:
        current_dir = os.path.dirname(os.path.abspath(__file__))
        bat_path = os.path.join(current_dir, "Second Brain.bat")
        desktop_path = os.path.join(os.path.expanduser("~"), "Desktop")
        shortcut_path = os.path.join(desktop_path, "Second Brain.lnk")
        
        # We will use PowerShell to create the Windows shortcut COM object natively
        ps_script = f"""
        $WshShell = New-Object -ComObject WScript.Shell
        $Shortcut = $WshShell.CreateShortcut("{shortcut_path}")
        $Shortcut.TargetPath = "{bat_path}"
        $Shortcut.WorkingDirectory = "{current_dir}"
        $Shortcut.IconLocation = "{icon_path}"
        $Shortcut.Description = "Launch your local AI Second Brain Memory Layer"
        $Shortcut.Save()
        """
        
        # Run PowerShell command
        import subprocess
        process = subprocess.run(
            ["powershell", "-Command", ps_script],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )
        
        if process.returncode == 0:
            print(f"Desktop shortcut created successfully at: {shortcut_path}")
            return True
        else:
            print(f"PowerShell failed: {process.stderr}")
            return False
            
    except Exception as e:
        print(f"Error creating shortcut: {e}")
        return False

def main():
    current_dir = os.path.dirname(os.path.abspath(__file__))
    
    # Ensure assets directory or place icon in backend directory
    backend_dir = os.path.join(current_dir, "backend")
    os.makedirs(backend_dir, exist_ok=True)
    icon_path = os.path.join(backend_dir, "icon.ico")
    
    # 1. Generate premium custom icon
    generate_ico(icon_path)
    
    # 2. Create the Desktop shortcut
    if os.name == "nt":
        create_desktop_shortcut(icon_path)
    else:
        print("Shortcut creation is only supported on Windows in this installer script.")

if __name__ == "__main__":
    main()
