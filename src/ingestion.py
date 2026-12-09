import os
import glob
from pypdf import PdfReader
from sentence_transformers import SentenceTransformer
import chromadb
from chromadb.config import Settings
from src import config

class DocumentIngector:
    def __init__(self):
        # We use a standard, lightweight local embedding model
        self.embedder = SentenceTransformer("all-MiniLM-L6-v2")
        self.chroma_client = chromadb.PersistentClient(path=config.VECTOR_DB_DIR)
        self.collection = self.chroma_client.get_or_create_collection(name="documents_collection")

    def _extract_text(self, file_path: str) -> str:
        _, ext = os.path.splitext(file_path.lower())
        text = ""
        
        if ext == ".pdf":
            try:
                reader = PdfReader(file_path)
                for page in reader.pages:
                    page_text = page.extract_text()
                    if page_text:
                        text += page_text + "\n"
            except Exception as e:
                print(f"Error reading PDF {file_path}: {e}")
        elif ext in [".txt", ".md"]:
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    text = f.read()
            except Exception as e:
                print(f"Error reading text/markdown {file_path}: {e}")
        return text

    def _chunk_text(self, text: str, chunk_size: int = 300, overlap: int = 50) -> list:
        """
        Chunk text using a sliding word-based window.
        Optimized for 300-word chunks and a 50-word overlap.
        """
        chunks = []
        words = text.split()
        
        i = 0
        while i < len(words):
            chunk = " ".join(words[i:i + chunk_size])
            chunks.append(chunk)
            i += (chunk_size - overlap)
        return chunks
    
    def run_ingestion(self):
        if not os.path.exists(config.DATA_DIR):
            os.makedirs(config.DATA_DIR)
            print(f"Created data directory at: {config.DATA_DIR}. Please add documents here.")
            return False

        files = []
        for ext in ("*.pdf", "*.txt", "*.md"):
            files.extend(glob.glob(os.path.join(config.DATA_DIR, ext)))

        if not files:
            print("No PDF, TXT, or MD files found to ingest.")
            return False

        all_chunks = []
        all_metadata = []
        all_ids = []
        id_counter = 0

        for file_path in files:
            print(f"Processing: {os.path.basename(file_path)}")
            raw_text = self._extract_text(file_path)
            if not raw_text.strip():
                continue
            
            chunks = self._chunk_text(raw_text)
            for chunk in chunks:
                all_chunks.append(chunk)
                all_metadata.append({"source": os.path.basename(file_path)})
                all_ids.append(f"doc_{id_counter}")
                id_counter += 1

        if all_chunks:
            # Generate local embeddings
            embeddings = self.embedder.encode(all_chunks).tolist()
            
            # Upsert into ChromaDB
            self.collection.add(
                embeddings=embeddings,
                documents=all_chunks,
                metadatas=all_metadata,
                ids=all_ids
            )
            print(f"Ingestion successful. Indexed {len(all_chunks)} chunks.")
            return True
        return False

    def query_context(self, query: str, top_k: int = 3) -> list:
        query_embedding = self.embedder.encode([query]).tolist()
        results = self.collection.query(
            query_embeddings=query_embedding,
            n_results=top_k
        )
        return results.get("documents", [[]])[0]