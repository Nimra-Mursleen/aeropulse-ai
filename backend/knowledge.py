"""
Lightweight RAG knowledge retriever for AeroPulse AI.

Uses the curated aviation knowledge base (data/knowledge_base.json) with
TF-IDF cosine-like keyword scoring by default (zero heavy PyTorch deps),
and automatically upgrades to the FAISS vector store if langchain + faiss +
sentence-transformers are installed.
"""
import json
import math
import os
import re
from collections import Counter
from typing import List, Dict

from .paths import get_base_dir

BASE_DIR = get_base_dir()
KB_PATH = os.path.join(BASE_DIR, "data", "knowledge_base.json")
FAISS_DIR = os.path.join(BASE_DIR, "flight_rag_store")

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has",
    "in", "is", "it", "of", "on", "or", "that", "the", "to", "was", "were",
    "will", "with", "this", "what", "how", "why", "can", "my", "i", "me",
}


def _tokenize(text: str) -> List[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return [t for t in tokens if len(t) > 1 and t not in STOPWORDS]


class KnowledgeRetriever:
    def __init__(self):
        self.docs: List[Dict] = []
        self.mode = "tfidf"
        self.faiss_retriever = None
        self._load_kb()
        self._build_tfidf()
        self._try_load_faiss()

    def _load_kb(self):
        if os.path.exists(KB_PATH):
            with open(KB_PATH, "r", encoding="utf-8") as f:
                self.docs = json.load(f)
        else:
            self.docs = []

    def _build_tfidf(self):
        self.doc_tfs = []
        df = Counter()
        for doc in self.docs:
            text = f"{doc['title']} {' '.join(doc.get('keywords', []))} {doc['content']}"
            tokens = _tokenize(text)
            tf = Counter(tokens)
            self.doc_tfs.append(tf)
            for term in tf:
                df[term] += 1

        n = max(len(self.docs), 1)
        self.idf = {term: math.log((n + 1) / (freq + 1)) + 1.0 for term, freq in df.items()}

    def _try_load_faiss(self):
        # Optional upgrade when heavy vector libs are installed
        if not os.path.isdir(FAISS_DIR):
            return
        try:
            from langchain_community.vectorstores import FAISS
            from langchain_huggingface import HuggingFaceEmbeddings

            embeddings = HuggingFaceEmbeddings(
                model_name="sentence-transformers/all-MiniLM-L6-v2"
            )
            vs = FAISS.load_local(
                FAISS_DIR,
                embeddings,
                allow_dangerous_deserialization=True,
            )
            self.faiss_retriever = vs.as_retriever(search_kwargs={"k": 3})
            self.mode = "faiss"
        except Exception:
            self.faiss_retriever = None
            self.mode = "tfidf"

    def retrieve(self, query: str, k: int = 3) -> List[Dict]:
        if self.faiss_retriever is not None:
            try:
                raw_docs = self.faiss_retriever.invoke(query)
                results = []
                for idx, d in enumerate(raw_docs[:k]):
                    src = d.metadata.get("source", f"doc_{idx}")
                    matched = next((x for x in self.docs if x["id"] == src), None)
                    results.append({
                        "id": src,
                        "title": matched["title"] if matched else src.replace("_", " ").title(),
                        "category": matched.get("category", "general") if matched else "general",
                        "content": d.page_content.strip(),
                    })
                if results:
                    return results
            except Exception:
                pass

        # Built-in TF-IDF + keyword boost retrieval
        q_tokens = _tokenize(query)
        q_set = set(q_tokens)
        q_lower = query.lower()

        scored = []
        for idx, doc in enumerate(self.docs):
            tf = self.doc_tfs[idx]
            score = 0.0
            for t in q_tokens:
                if t in tf:
                    score += (1 + math.log(tf[t])) * self.idf.get(t, 1.0)
            # Boost exact curated keyword hits
            for kw in doc.get("keywords", []):
                if kw in q_lower:
                    score += 3.5
                elif kw in q_set:
                    score += 2.0
            # Title boost
            for t in _tokenize(doc["title"]):
                if t in q_set:
                    score += 1.5
            scored.append((score, doc))

        scored.sort(key=lambda x: x[0], reverse=True)
        top = [d for s, d in scored[:k] if s > 0]
        if not top:
            top = self.docs[:k]
        return [
            {
                "id": d["id"],
                "title": d["title"],
                "category": d.get("category", "general"),
                "content": d["content"],
            }
            for d in top
        ]
