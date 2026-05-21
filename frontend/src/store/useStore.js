import { create } from 'zustand';

const useStore = create((set, get) => ({
  // Core State
  activePage: 'dashboard',
  systemStatus: {
    total_files: 0,
    total_history: 0,
    total_chats: 0,
    vector_embeddings: 0,
    sqlite_db_size_mb: 0.0,
    indexing_paused: false,
    ollama_running: false,
    pulled_models: [],
    selected_model: 'llama3.2',
    watched_folders: []
  },
  settings: {
    watched_folders: [],
    exclusions: [],
    selected_model: 'llama3.2',
    indexing_paused: false
  },
  
  // Search & Q&A
  searchQuery: '',
  searchFilters: { filetype: null },
  searchResults: [],
  aiAnswer: '',
  aiSources: [],
  isSearching: false,
  
  // Chat History
  chatSessions: [],
  currentSessionId: null,
  chatMessages: [],
  
  // File Explorer
  filesData: { files: [], total: 0, page: 1, limit: 50 },
  historyData: { history: [], total: 0, page: 1, limit: 50 },
  selectedFile: null,
  isFileDrawerOpen: false,
  filePreview: null,
  isFilePreviewLoading: false,

  // --- ACTIONS ---
  
  setPage: (page) => set({ activePage: page }),
  
  fetchStatus: async () => {
    try {
      const res = await fetch('/api/status');
      if (res.ok) {
        const data = await res.json();
        set({ systemStatus: data });
        // Automatically sync paused state to in-memory state
        if (data.indexing_paused !== get().settings.indexing_paused) {
          set(state => ({ settings: { ...state.settings, indexing_paused: data.indexing_paused } }));
        }
      }
    } catch (err) {
      console.error("Store: Error fetching status:", err);
    }
  },
  
  fetchSettings: async () => {
    try {
      const res = await fetch('/api/settings');
      if (res.ok) {
        const data = await res.json();
        set({ settings: data });
      }
    } catch (err) {
      console.error("Store: Error fetching settings:", err);
    }
  },

  updateSettings: async (updated) => {
    try {
      const res = await fetch('/api/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(updated)
      });
      if (res.ok) {
        const data = await res.json();
        set({ settings: data });
        get().fetchStatus();
      }
    } catch (err) {
      console.error("Store: Error updating settings:", err);
    }
  },

  toggleIndexing: async () => {
    const isPaused = get().systemStatus.indexing_paused;
    const endpoint = isPaused ? '/api/indexing/resume' : '/api/indexing/pause';
    try {
      const res = await requestsPost(endpoint);
      if (res) {
        get().fetchStatus();
      }
    } catch (err) {
      console.error("Store: Error toggling indexing:", err);
    }
  },

  triggerReindex: async () => {
    try {
      await fetch('/api/reindex', { method: 'POST' });
      get().fetchStatus();
    } catch (err) {
      console.error("Store: Error triggering reindex:", err);
    }
  },

  // Files List
  fetchFiles: async (query = '', filetype = null, page = 1) => {
    try {
      let url = `/api/files?page=${page}&limit=50`;
      if (query) url += `&query=${encodeURIComponent(query)}`;
      if (filetype) url += `&filetype=${filetype}`;
      
      const res = await fetch(url);
      if (res.ok) {
        const data = await res.json();
        set({ filesData: data });
      }
    } catch (err) {
      console.error("Store: Error fetching files list:", err);
    }
  },

  selectFile: async (file) => {
    if (!file) {
      set({ selectedFile: null, isFileDrawerOpen: false, filePreview: null });
      return;
    }
    set({ selectedFile: file, isFileDrawerOpen: true, filePreview: null, isFilePreviewLoading: true });
    try {
      const res = await fetch(`/api/files/${file.id}/preview`);
      if (res.ok) {
        const data = await res.json();
        set({ filePreview: data, isFilePreviewLoading: false });
      } else {
        set({ isFilePreviewLoading: false });
      }
    } catch (err) {
      console.error("Store: Error fetching file preview:", err);
      set({ isFilePreviewLoading: false });
    }
  },

  forgetFile: async (fileId) => {
    try {
      const res = await fetch(`/api/files/${fileId}`, { method: 'DELETE' });
      if (res.ok) {
        set({ selectedFile: null, isFileDrawerOpen: false });
        get().fetchFiles();
        get().fetchStatus();
      }
    } catch (err) {
      console.error("Store: Error forgetting file:", err);
    }
  },

  // History List
  fetchHistory: async (query = '', domain = '', page = 1) => {
    try {
      let url = `/api/history?page=${page}&limit=50`;
      if (query) url += `&query=${encodeURIComponent(query)}`;
      if (domain) url += `&domain=${encodeURIComponent(domain)}`;
      
      const res = await fetch(url);
      if (res.ok) {
        const data = await res.json();
        set({ historyData: data });
      }
    } catch (err) {
      console.error("Store: Error fetching browser history:", err);
    }
  },

  // Semantic Search & Q&A
  performSearch: async (query, sessionId = null, filters = null) => {
    set({ isSearching: true, searchQuery: query, searchFilters: filters || { filetype: null } });
    try {
      const res = await fetch('/api/search', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          query,
          session_id: sessionId || get().currentSessionId,
          filters: filters || {}
        })
      });
      if (res.ok) {
        const data = await res.json();
        set({
          searchResults: data.results || [],
          aiAnswer: data.ai_answer || '',
          aiSources: data.sources || [],
          currentSessionId: data.session_id,
          isSearching: false
        });
        get().loadChatSessions();
        if (data.session_id) {
          get().loadChatMessages(data.session_id);
        }
      } else {
        set({ isSearching: false });
      }
    } catch (err) {
      console.error("Store: Search failed:", err);
      set({ isSearching: false });
    }
  },

  clearSearch: () => set({ searchResults: [], aiAnswer: '', aiSources: [], currentSessionId: null, chatMessages: [] }),

  // Chat sessions
  loadChatSessions: async () => {
    try {
      const res = await fetch('/api/chat/sessions');
      if (res.ok) {
        const data = await res.json();
        set({ chatSessions: data });
      }
    } catch (err) {
      console.error("Store: Error loading chat sessions:", err);
    }
  },

  loadChatMessages: async (sessionId) => {
    if (!sessionId) return;
    try {
      const res = await fetch(`/api/chat/sessions/${sessionId}`);
      if (res.ok) {
        const data = await res.json();
        set({ chatMessages: data.messages || [], currentSessionId: sessionId });
      }
    } catch (err) {
      console.error("Store: Error loading messages:", err);
    }
  },

  deleteChatSession: async (sessionId) => {
    try {
      const res = await fetch(`/api/chat/sessions/${sessionId}`, { method: 'DELETE' });
      if (res.ok) {
        get().loadChatSessions();
        if (get().currentSessionId === sessionId) {
          set({ currentSessionId: null, chatMessages: [], aiAnswer: '', aiSources: [], searchResults: [] });
        }
      }
    } catch (err) {
      console.error("Store: Error deleting session:", err);
    }
  },

  forgetLastHour: async () => {
    try {
      const res = await fetch('/api/forget/last-hour', { method: 'POST' });
      if (res.ok) {
        get().fetchStatus();
        get().fetchFiles();
        get().fetchHistory();
        return await res.json();
      }
    } catch (err) {
      console.error("Store: Error forgetting last hour:", err);
    }
    return null;
  },

  wipeData: async () => {
    try {
      const res = await fetch('/api/wipe', { method: 'POST' });
      if (res.ok) {
        get().fetchStatus();
        get().fetchFiles();
        get().fetchHistory();
        get().clearSearch();
        get().loadChatSessions();
        return true;
      }
    } catch (err) {
      console.error("Store: Error wiping database:", err);
    }
    return false;
  }
}));

// Helper method for post requests
async function requestsPost(url) {
  try {
    const res = await fetch(url, { method: 'POST' });
    return res.ok;
  } catch (err) {
    console.error(`Post to ${url} failed:`, err);
    return false;
  }
}

export default useStore;
