import os
import json
from pathlib import Path

# Paths
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
CONFIG_FILE = DATA_DIR / "config.json"

# Ensure data directory exists
os.makedirs(DATA_DIR, exist_ok=True)

# Default configuration settings
DEFAULT_CONFIG = {
    "watched_folders": [],
    "exclusions": [
        {"type": "folder", "value": os.path.expanduser("~/.ssh")},
        {"type": "folder", "value": os.path.expanduser("~/.gnupg")},
        {"type": "folder", "value": "C:\\Windows" if os.name == "nt" else "/System"},
        {"type": "folder", "value": "node_modules"},
        {"type": "folder", "value": ".git"},
        {"type": "extension", "value": ".key"},
        {"type": "extension", "value": ".pem"},
        {"type": "extension", "value": ".env"},
        {"type": "extension", "value": ".p12"},
        {"type": "extension", "value": ".pfx"},
        {"type": "keyword", "value": "passwords"},
        {"type": "keyword", "value": "secrets"}
    ],
    "selected_model": "llama3.2",
    "indexing_schedule": "always",
    "indexing_paused": False
}

# Dynamic in-memory flags
INDEXING_PAUSED = False

def load_config():
    global INDEXING_PAUSED
    if not CONFIG_FILE.exists():
        save_config(DEFAULT_CONFIG)
        INDEXING_PAUSED = DEFAULT_CONFIG["indexing_paused"]
        return DEFAULT_CONFIG
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            config = json.load(f)
            # Ensure standard default exclusions are merged if not exists
            if "exclusions" not in config:
                config["exclusions"] = DEFAULT_CONFIG["exclusions"]
            if "selected_model" not in config:
                config["selected_model"] = "llama3.2"
            if "watched_folders" not in config:
                config["watched_folders"] = []
            if "indexing_paused" not in config:
                config["indexing_paused"] = False
            
            INDEXING_PAUSED = config.get("indexing_paused", False)
            return config
    except Exception as e:
        print(f"Error loading config, resetting to default: {e}")
        INDEXING_PAUSED = DEFAULT_CONFIG["indexing_paused"]
        return DEFAULT_CONFIG

def save_config(config_data):
    global INDEXING_PAUSED
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(config_data, f, indent=4, ensure_ascii=False)
        INDEXING_PAUSED = config_data.get("indexing_paused", False)
        return True
    except Exception as e:
        print(f"Error saving config: {e}")
        return False

def get_setting(key, default=None):
    config = load_config()
    return config.get(key, default)

def update_setting(key, value):
    config = load_config()
    config[key] = value
    return save_config(config)

# Initialize configuration
load_config()
