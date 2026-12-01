# backend/app/assistant/rag_store.py

from pathlib import Path
from typing import Any, Optional

import chromadb
from chromadb.config import Settings

from app.assistant.ollama_client import ollama_client
from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class RagStore:
    def __init__(self):
        cfg = load_yaml_config("assistant_config.yaml")["rag"]
        self.enabled = bool(cfg["enabled"])
        self.dir = cfg["chroma_dir"]
        self.top_k = int(cfg["top_k"])
        self.min_sim = float(cfg["min_similarity"])
        Path(self.dir).mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(
            path=self.dir, settings=Settings(anonymized_telemetry=False)
        )
        self._collections: dict[str, Any] = {}
        for key, name in cfg["collections"].items():
            self._collections[key] = self._client.get_or_create_collection(name=name)

    def _embed(self, text: str) -> list[float]:
        return ollama_client.embed(text[:2000])

    def upsert(
        self,
        collection: str,
        doc_id: str,
        text: str,
        metadata: Optional[dict[str, Any]] = None,
    ):
        if not self.enabled or collection not in self._collections:
            return
        try:
            emb = self._embed(text)
            if not emb:
                return
            self._collections[collection].upsert(
                ids=[str(doc_id)],
                embeddings=[emb],
                documents=[text[:2000]],
                metadatas=[metadata or {}],
            )
        except Exception as e:
            logger.debug(f"RAG upsert {collection}/{doc_id} error: {e}")

    def search(
        self,
        query: str,
        collection: Optional[str] = None,
        k: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        limit_k = k or self.top_k
        emb = self._embed(query)
        if not emb:
            return []
        colls = [collection] if collection else list(self._collections.keys())
        results: list[dict[str, Any]] = []
        for c in colls:
            if c not in self._collections:
                continue
            try:
                r = self._collections[c].query(
                    query_embeddings=[emb], n_results=limit_k
                )
                docs = r.get("documents") or [[]]
                distances = r.get("distances") or [[]]
                metadatas = r.get("metadatas") or [[{}]]

                doc_list = docs[0] if len(docs) > 0 else []
                dist_list = distances[0] if len(distances) > 0 else []
                meta_list = metadatas[0] if len(metadatas) > 0 else []

                for i, doc in enumerate(doc_list):
                    dist = float(dist_list[i]) if i < len(dist_list) else 1.0
                    sim = 1.0 - dist
                    if sim >= self.min_sim:
                        meta = meta_list[i] if i < len(meta_list) else {}
                        results.append(
                            {
                                "collection": c,
                                "doc": doc,
                                "metadata": meta,
                                "similarity": round(sim, 3),
                            }
                        )
            except Exception as e:
                logger.debug(f"RAG search {c} error: {e}")
        results.sort(key=lambda x: x["similarity"], reverse=True)
        return results[:limit_k]

    def count(self) -> dict[str, int]:
        return {k: v.count() for k, v in self._collections.items()}


rag_store = RagStore()
