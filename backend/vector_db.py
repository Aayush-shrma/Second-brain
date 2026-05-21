import os
import json
import io
import numpy as np
from pathlib import Path
from backend.sqlite_db import get_db_connection

# ChromaDB or NumPy Fallback flag
USE_CHROMADB = False
CHROMA_CLIENT = None
CHROMA_COLLECTION = None

# Attempt to load ChromaDB
try:
    import chromadb
    from chromadb.config import Settings
    BASE_DIR = Path(__file__).resolve().parent.parent
    CHROMA_PATH = str(BASE_DIR / "data" / "chroma")
    
    CHROMA_CLIENT = chromadb.PersistentClient(path=CHROMA_PATH)
    # Create or get collection
    CHROMA_COLLECTION = CHROMA_CLIENT.get_or_create_collection(
        name="second_brain_files",
        metadata={"hnsw:space": "cosine"}
    )
    USE_CHROMADB = True
    print("Using ChromaDB for vector storage.")
except Exception as e:
    print(f"ChromaDB not available or failed to load ({e}). Using SQLite + NumPy Fallback Vector Store.")
    USE_CHROMADB = False


class FallbackVectorStore:
    """
    NumPy-based Vector Store using SQLite as the backing storage.
    Performs in-memory matrix operations for fast cosine similarity calculations.
    """
    
    @staticmethod
    def serialize_array(array):
        """Serialize a numpy array into raw bytes using np.save"""
        out = io.BytesIO()
        np.save(out, np.array(array, dtype=np.float32))
        return out.getvalue()
        
    @staticmethod
    def deserialize_array(bytes_data):
        """Deserialize raw bytes back into a numpy array"""
        return np.load(io.BytesIO(bytes_data))

    def add(self, vector_id, document, embedding_vector, metadata):
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Serialize the numpy array
        embedding_blob = self.serialize_array(embedding_vector)
        metadata_str = json.dumps(metadata)
        
        cursor.execute(
            "INSERT OR REPLACE INTO embeddings (id, document, embedding, metadata) VALUES (?, ?, ?, ?);",
            (vector_id, document, embedding_blob, metadata_str)
        )
        conn.commit()
        conn.close()

    def query(self, query_embedding, n_results=20):
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("SELECT id, document, embedding, metadata FROM embeddings;")
        rows = cursor.fetchall()
        conn.close()
        
        if not rows:
            return []
            
        ids = []
        documents = []
        embeddings_list = []
        metadatas = []
        
        # Deserialize all embeddings
        for row in rows:
            try:
                emb = self.deserialize_array(row['embedding'])
                ids.append(row['id'])
                documents.append(row['document'])
                embeddings_list.append(emb)
                metadatas.append(json.loads(row['metadata']))
            except Exception as e:
                print(f"Error loading embedding for row {row['id']}: {e}")
                continue
                
        if not embeddings_list:
            return []
            
        # Convert to numpy matrices
        matrix = np.array(embeddings_list, dtype=np.float32) # Shape: (N, D)
        query_vec = np.array(query_embedding, dtype=np.float32) # Shape: (D,)
        
        # Calculate Cosine Similarity: dot(matrix, query) / (norm(matrix, axis=1) * norm(query))
        dot_products = np.dot(matrix, query_vec)
        matrix_norms = np.linalg.norm(matrix, axis=1)
        query_norm = np.linalg.norm(query_vec)
        
        # Avoid division by zero
        matrix_norms[matrix_norms == 0] = 1e-10
        if query_norm == 0:
            query_norm = 1e-10
            
        similarities = dot_products / (matrix_norms * query_norm)
        
        # Zip, filter by threshold > 0.3, and sort
        results = []
        for i in range(len(ids)):
            score = float(similarities[i])
            if score > 0.3:
                results.append({
                    "id": ids[i],
                    "document": documents[i],
                    "metadata": metadatas[i],
                    "distance": 1.0 - score, # Distance is 1 - similarity
                    "similarity": score
                })
                
        # Sort by similarity descending (highest similarity first)
        results.sort(key=lambda x: x["similarity"], reverse=True)
        return results[:n_results]

    def delete(self, vector_id):
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM embeddings WHERE id = ?;", (vector_id,))
        conn.commit()
        conn.close()

    def count(self):
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM embeddings;")
        count = cursor.fetchone()[0]
        conn.close()
        return count

    def wipe(self):
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM embeddings;")
        conn.commit()
        conn.close()


# Instantiate fallback store
fallback_store = FallbackVectorStore()

def add_embedding(vector_id, document, embedding_vector, metadata):
    """
    Inserts an embedding vector into the vector database.
    """
    if USE_CHROMADB and CHROMA_COLLECTION:
        try:
            CHROMA_COLLECTION.add(
                ids=[vector_id],
                documents=[document],
                embeddings=[[float(x) for x in embedding_vector]],
                metadatas=[metadata]
            )
            return True
        except Exception as e:
            print(f"ChromaDB add error: {e}. Falling back to SQLite store.")
            
    # Fallback to SQLite
    fallback_store.add(vector_id, document, embedding_vector, metadata)
    return True

def query_embeddings(query_vector, n_results=20):
    """
    Query nearest neighbors based on a query vector.
    """
    if USE_CHROMADB and CHROMA_COLLECTION:
        try:
            results = CHROMA_COLLECTION.query(
                query_embeddings=[[float(x) for x in query_vector]],
                n_results=n_results
            )
            
            # Format to consistent output
            formatted = []
            if results and results["ids"] and results["ids"][0]:
                for i in range(len(results["ids"][0])):
                    # ChromaDB distance can be L2, IP, or Cosine. We assume it's cosine distance
                    dist = results["distances"][0][i] if results["distances"] else 0.5
                    sim = 1.0 - dist
                    formatted.append({
                        "id": results["ids"][0][i],
                        "document": results["documents"][0][i] if results["documents"] else "",
                        "metadata": results["metadatas"][0][i] if results["metadatas"] else {},
                        "distance": dist,
                        "similarity": sim
                    })
            return formatted
        except Exception as e:
            print(f"ChromaDB query error: {e}. Falling back to SQLite query.")
            
    # Fallback SQLite
    return fallback_store.query(query_vector, n_results=n_results)

def delete_embedding(vector_id):
    """
    Deletes a specific embedding by ID.
    """
    if USE_CHROMADB and CHROMA_COLLECTION:
        try:
            CHROMA_COLLECTION.delete(ids=[vector_id])
            return True
        except Exception as e:
            print(f"ChromaDB delete error: {e}. Falling back to SQLite delete.")
            
    fallback_store.delete(vector_id)
    return True

def has_embedding(vector_id):
    """
    Checks if a vector ID is present in the vector database.
    """
    if USE_CHROMADB and CHROMA_COLLECTION:
        try:
            res = CHROMA_COLLECTION.get(ids=[vector_id])
            return len(res.get("ids", [])) > 0
        except Exception:
            pass
            
    # Fallback to checking SQLite embeddings
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT 1 FROM embeddings WHERE id = ?;", (vector_id,))
    row = cursor.fetchone()
    conn.close()
    return row is not None

def count_embeddings():
    """
    Returns the total number of stored embeddings.
    """
    if USE_CHROMADB and CHROMA_COLLECTION:
        try:
            return CHROMA_COLLECTION.count()
        except Exception as e:
            print(f"ChromaDB count error: {e}. Falling back to SQLite count.")
            
    return fallback_store.count()

def wipe_all_embeddings():
    """
    Purges all vector embeddings.
    """
    global CHROMA_COLLECTION
    if USE_CHROMADB and CHROMA_COLLECTION:
        try:
            CHROMA_CLIENT.delete_collection("second_brain_files")
            CHROMA_COLLECTION = CHROMA_CLIENT.create_collection(
                name="second_brain_files",
                metadata={"hnsw:space": "cosine"}
            )
            return True
        except Exception as e:
            print(f"ChromaDB wipe error: {e}. Falling back to SQLite wipe.")
            
    fallback_store.wipe()
    return True
