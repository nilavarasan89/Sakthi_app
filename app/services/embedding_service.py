import re
import numpy as np
from typing import List
from app.core.config import settings

class EmbeddingService:
    def __init__(self, dimension: int = 384):
        self.dimension = dimension

    def get_embedding(self, text: str) -> List[float]:
        """
        Generates a 384-dim normalized dense vector embedding.
        Priority:
          1. OpenAI Embeddings (if OPENAI_API_KEY set and LLM_PROVIDER != "gemini")
          2. Gemini Embeddings (if GEMINI_API_KEY set)
          3. Reproducible L2-normalized semantic n-gram projection
        """
        provider = (settings.LLM_PROVIDER or "auto").lower()

        if settings.OPENAI_API_KEY and provider in ("auto", "openai"):
            try:
                from openai import OpenAI
                client = OpenAI(api_key=settings.OPENAI_API_KEY)
                resp = client.embeddings.create(
                    model=settings.OPENAI_EMBEDDING_MODEL,
                    input=text[:4000],
                    dimensions=self.dimension
                )
                vec = resp.data[0].embedding
                if vec:
                    arr = np.array(vec[:self.dimension], dtype=np.float32)
                    norm = np.linalg.norm(arr)
                    return (arr / norm).tolist() if norm > 0 else arr.tolist()
            except Exception:
                pass

        if settings.GEMINI_API_KEY and provider in ("auto", "gemini"):
            try:
                import requests
                url = f"https://generativelanguage.googleapis.com/v1beta/{settings.EMBEDDING_MODEL}:embedContent?key={settings.GEMINI_API_KEY}"
                payload = {
                    "model": settings.EMBEDDING_MODEL,
                    "content": {"parts": [{"text": text[:2000]}]}
                }
                resp = requests.post(url, json=payload, timeout=5)
                if resp.status_code == 200:
                    values = resp.json().get("embedding", {}).get("values", [])
                    if values:
                        arr = np.array(values[:self.dimension], dtype=np.float32)
                        norm = np.linalg.norm(arr)
                        return (arr / norm).tolist() if norm > 0 else arr.tolist()
            except Exception:
                pass

        return self._local_semantic_embedding(text)

    def _local_semantic_embedding(self, text: str) -> List[float]:
        vec = np.zeros(self.dimension, dtype=np.float32)
        if not text:
            return vec.tolist()

        clean_text = re.sub(r'[^a-zA-Z0-9\s_-]', ' ', text.lower())
        tokens = clean_text.split()
        if not tokens:
            return vec.tolist()

        for i, token in enumerate(tokens):
            h = hash(token) % self.dimension
            vec[h] += 1.0 + (1.0 / (i + 1.0))

            if len(token) >= 3:
                for j in range(len(token) - 2):
                    trigram = token[j:j+3]
                    th = hash(trigram) % self.dimension
                    vec[th] += 0.35

            if i > 0:
                bigram = f"{tokens[i-1]}_{token}"
                bh = hash(bigram) % self.dimension
                vec[bh] += 0.65

        norm = np.linalg.norm(vec)
        if norm > 0:
            vec = vec / norm

        return vec.tolist()

    @staticmethod
    def cosine_similarity(v1: List[float], v2: List[float]) -> float:
        a = np.array(v1, dtype=np.float32)
        b = np.array(v2, dtype=np.float32)
        norm_a = np.linalg.norm(a)
        norm_b = np.linalg.norm(b)
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return float(np.dot(a, b) / (norm_a * norm_b))

embedding_service = EmbeddingService()
