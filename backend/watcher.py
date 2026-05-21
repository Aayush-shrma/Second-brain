import os
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

from backend.config import get_setting
import backend.config as config
from backend.indexer import index_file, purge_file_index

class FileSystemWatcherHandler(FileSystemEventHandler):
    """
    Event handler that intercepts filesystem changes and queues files for indexing.
    """
    
    def on_created(self, event):
        if event.is_directory:
            return
        if config.INDEXING_PAUSED or get_setting("indexing_paused", False):
            return
        print(f"Watcher: File created -> {event.src_path}")
        # Add slight delay to make sure file write completes
        import time
        time.sleep(0.5)
        index_file(event.src_path)

    def on_modified(self, event):
        if event.is_directory:
            return
        if config.INDEXING_PAUSED or get_setting("indexing_paused", False):
            return
        print(f"Watcher: File modified -> {event.src_path}")
        import time
        time.sleep(0.5)
        index_file(event.src_path)

    def on_deleted(self, event):
        if event.is_directory:
            return
        print(f"Watcher: File deleted -> {event.src_path}")
        purge_file_index(event.src_path)


class WatcherManager:
    """
    Manager that controls the lifecycle of watchdog Observers.
    Can start, stop, and restart monitoring threads dynamically.
    """
    def __init__(self):
        self.observer = None
        self.watched_paths = set()

    def start(self):
        self.stop()
        
        folders = get_setting("watched_folders", [])
        if not folders:
            print("Watcher: No watched folders configured.")
            return False
            
        self.observer = Observer()
        handler = FileSystemWatcherHandler()
        self.watched_paths = set()
        
        for folder in folders:
            if os.path.exists(folder):
                try:
                    self.observer.schedule(handler, path=folder, recursive=True)
                    self.watched_paths.add(folder)
                    print(f"Watcher: Monitoring directory -> {folder}")
                except Exception as e:
                    print(f"Watcher: Error monitoring {folder}: {e}")
                    
        if self.watched_paths:
            self.observer.start()
            print("Watcher: Background filesystem observer thread started.")
            return True
        else:
            self.observer = None
            return False

    def stop(self):
        if self.observer:
            try:
                self.observer.stop()
                self.observer.join()
            except Exception:
                pass
            self.observer = None
            self.watched_paths = set()
            print("Watcher: Monitoring stopped.")

    def restart(self):
        print("Watcher: Restarting observer...")
        self.start()

# Global singleton
watcher_manager = WatcherManager()
