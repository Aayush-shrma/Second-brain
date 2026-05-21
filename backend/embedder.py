import hashlib
import numpy as np

# Embedding dimensions (all-MiniLM-L6-v2 uses 384 dimensions)
EMBEDDING_DIM = 384
EMBEDDING_MODEL = None
EMBEDDING_STATUS = "Not Loaded"

# Load sentence-transformers lazily to avoid blocking server startup
def load_embedding_model():
    global EMBEDDING_MODEL, EMBEDDING_STATUS
    if EMBEDDING_MODEL is not None:
        return EMBEDDING_MODEL
    
    if EMBEDDING_STATUS == "Loading...":
        return None
        
    try:
        from sentence_transformers import SentenceTransformer
        EMBEDDING_STATUS = "Loading..."
        print("SentenceTransformers: Loading/Downloading 'all-MiniLM-L6-v2' model...")
        EMBEDDING_MODEL = SentenceTransformer("all-MiniLM-L6-v2")
        EMBEDDING_STATUS = "Ready (Sentence-Transformers)"
        print("SentenceTransformers loaded successfully.")
        return EMBEDDING_MODEL
    except Exception as e:
        print(f"SentenceTransformers could not be loaded ({e}). Will fall back to Ollama or Failsafe embedder.")
        EMBEDDING_STATUS = "Sentence-Transformers Error. Using Fallback."
        return None

def get_hash_embedding(text):
    """
    Failsafe: Generates a deterministic pseudo-embedding of size EMBEDDING_DIM based on the text contents.
    Ensures vector databases never crash due to lack of an embedding model.
    """
    # Deterministic generation using SHA-256 blocks
    vector = []
    # Create multiple hashes to pad out to EMBEDDING_DIM (384 values)
    # 384 float values = 12 hashes of 32 bytes (each byte represents a coordinate value)
    for i in range(12):
        hasher = hashlib.sha256()
        hasher.update(f"{text}_chunk_{i}".encode("utf-8"))
        digest = hasher.digest()
        # Unpack bytes into floats
        for b in digest:
            vector.append(float(b) / 255.0 - 0.5) # range -0.5 to 0.5
            
    # Truncate or pad to exactly EMBEDDING_DIM
    vector = vector[:EMBEDDING_DIM]
    while len(vector) < EMBEDDING_DIM:
        vector.append(0.0)
        
    # Normalize vector to unit length
    arr = np.array(vector, dtype=np.float32)
    norm = np.linalg.norm(arr)
    if norm > 0:
        arr = arr / norm
    return arr.tolist()

def get_ollama_embedding(text, model="llama3.2"):
    """
    Attempts to get embeddings from local Ollama service.
    """
    try:
        import ollama
        response = ollama.embeddings(model=model, prompt=text)
        vector = response.get("embedding", [])
        if vector:
            # Map/resize vector to EMBEDDING_DIM (384) if different (llama3.2 embeddings might be different dimension, e.g. 3072)
            # Standard resize/pooling to make it uniform
            arr = np.array(vector, dtype=np.float32)
            if len(arr) != EMBEDDING_DIM:
                # Simple interpolation or resampling to 384 dimensions
                x_old = np.linspace(0, 1, len(arr))
                x_new = np.linspace(0, 1, EMBEDDING_DIM)
                arr = np.interp(x_new, x_old, arr)
            
            # Normalize
            norm = np.linalg.norm(arr)
            if norm > 0:
                arr = arr / norm
            return arr.tolist()
    except Exception as e:
        print(f"Ollama embedding fetch failed: {e}")
    return None

def embed_text(text):
    """
    Primary embedding handler. Generates a 384-dimensional vector.
    """
    model = load_embedding_model()
    if model:
        try:
            vector = model.encode(text)
            return vector.tolist()
        except Exception as e:
            print(f"SentenceTransformers encode error: {e}")
            
    # Try Ollama embeddings
    ollama_vec = get_ollama_embedding(text)
    if ollama_vec is not None:
        return ollama_vec
        
    # Failsafe hash-based embedding
    return get_hash_embedding(text)
