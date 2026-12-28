import json
import re
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup
from langchain_community.vectorstores import FAISS
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from rank_bm25 import BM25Okapi

from app.config import get_settings
from app.models.schemas import LanguageCode, SchemeScope, SourceEvidence

KERALA_EXCLUDE_TERMS = (
    "crop insurance scheme: kerala",
    "kerala paddy",
    "kerala state",
)


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9\u0b80-\u0bff]+", text.lower())


class HybridRAGService:
    """Dense (FAISS) + Sparse (BM25) + LLM Reranker + conditional Web-BM25 fallback."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.index_dir = Path(self.settings.faiss_index_dir)
        self.corpus_path = Path("data/processed/paddy_schemes.json")
        self.snapshot_path = Path("data/snapshots/tnau_schemes.html")
        self.fallback_score_threshold = 0.45

        embed_model = getattr(
            self.settings,
            "openai_embedding_model",
            getattr(self.settings, "openai_embed_model", "text-embedding-3-small"),
        )
        chat_model = getattr(
            self.settings,
            "openai_chat_model",
            "gpt-4o-mini",
        )

        self.embeddings = OpenAIEmbeddings(
            model=embed_model,
            api_key=self.settings.openai_api_key or None,
        )
        self.llm = ChatOpenAI(
            model=chat_model,
            temperature=0.1,
            api_key=self.settings.openai_api_key or None,
        )

        self._vectorstore: FAISS | None = None
        self._corpus: list[dict[str, Any]] = []
        self._bm25: BM25Okapi | None = None
        self._load_indexes()

    def _load_indexes(self) -> None:
        if (self.index_dir / "index.faiss").exists() and (
            self.index_dir / "index.pkl"
        ).exists():
            try:
                self._vectorstore = FAISS.load_local(
                    str(self.index_dir),
                    self.embeddings,
                    allow_dangerous_deserialization=True,
                )
            except Exception:
                self._vectorstore = None

        if self.corpus_path.exists():
            try:
                raw = json.loads(self.corpus_path.read_text(encoding="utf-8"))
                self._corpus = [row for row in raw if not self._is_kerala_excluded(row)]
                tokenized = [_tokenize(self._row_to_text(row)) for row in self._corpus]
                if tokenized:
                    self._bm25 = BM25Okapi(tokenized)
            except Exception:
                self._corpus = []
                self._bm25 = None

    @staticmethod
    def _is_kerala_excluded(row: dict[str, Any]) -> bool:
        haystack = " ".join(
            [
                str(row.get("title", "")),
                str(row.get("summary", "")),
                str(row.get("scope", "")),
            ]
        ).lower()
        return any(term in haystack for term in KERALA_EXCLUDE_TERMS)

    @staticmethod
    def _row_to_text(row: dict[str, Any]) -> str:
        benefits = "; ".join(row.get("benefits") or [])
        return (
            f"Scheme: {row.get('title', '')} "
            f"Category: {row.get('category', 'general_paddy_scheme')} "
            f"Scope: {row.get('scope', 'all')} "
            f"Summary: {row.get('summary', '')} "
            f"Benefits: {benefits}"
        )

    @staticmethod
    def _scope_matches(row_scope: str, requested_scope: SchemeScope) -> bool:
        if requested_scope == "all":
            return True
        normalized = (row_scope or "all").lower()
        return normalized in (requested_scope, "all")

    def _dense_candidates(
        self, query: str, scope: SchemeScope, k: int = 8
    ) -> list[dict[str, Any]]:
        if self._vectorstore is None:
            return []
        try:
            docs_and_scores = self._vectorstore.similarity_search_with_score(
                query, k=k * 2
            )
        except Exception:
            return []

        out: list[dict[str, Any]] = []
        for doc, dist in docs_and_scores:
            meta = doc.metadata or {}
            row_scope = str(meta.get("scope", "all"))
            if not self._scope_matches(row_scope, scope):
                continue
            title = str(meta.get("title", "TNAU Paddy Scheme"))
            text = doc.page_content or ""
            if any(term in f"{title} {text}".lower() for term in KERALA_EXCLUDE_TERMS):
                continue
            score = 1.0 / (1.0 + max(float(dist), 0.0))
            out.append(
                {
                    "title": title,
                    "url": str(meta.get("url") or self.settings.tnau_schemes_url),
                    "text": text,
                    "dense_score": score,
                    "engine": "faiss",
                }
            )
            if len(out) >= k:
                break
        return out

    def _sparse_candidates(
        self, query: str, scope: SchemeScope, k: int = 8
    ) -> list[dict[str, Any]]:
        if self._bm25 is None or not self._corpus:
            return []
        tokens = _tokenize(query)
        if not tokens:
            return []
        scores = self._bm25.get_scores(tokens)
        ranked_idx = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)

        max_score = max((float(scores[i]) for i in ranked_idx[:k]), default=1.0) or 1.0
        out: list[dict[str, Any]] = []
        for idx in ranked_idx:
            row = self._corpus[idx]
            if not self._scope_matches(str(row.get("scope", "all")), scope):
                continue
            norm_score = max(float(scores[idx]), 0.0) / max_score
            out.append(
                {
                    "title": str(row.get("title", "TNAU Paddy Scheme")),
                    "url": str(row.get("url") or self.settings.tnau_schemes_url),
                    "text": self._row_to_text(row),
                    "sparse_score": norm_score,
                    "engine": "bm25",
                }
            )
            if len(out) >= k:
                break
        return out

    def _fuse_and_rerank(
        self, query: str, candidates: list[dict[str, Any]], top_k: int
    ) -> list[SourceEvidence]:
        merged: dict[str, dict[str, Any]] = {}
        for item in candidates:
            key = item["title"].strip().lower()
            existing = merged.get(key)
            score = max(
                float(item.get("dense_score", 0.0)),
                float(item.get("sparse_score", 0.0)),
            )
            if existing is None or score > existing["_score"]:
                merged[key] = {**item, "_score": score}

        ordered = sorted(merged.values(), key=lambda x: x["_score"], reverse=True)[
            : max(top_k * 2, 6)
        ]
        if not ordered:
            return []

        q_tokens = set(_tokenize(query))
        reranked: list[SourceEvidence] = []
        for item in ordered:
            doc_tokens = set(_tokenize(item["text"]))
            overlap = (
                (len(q_tokens & doc_tokens) / max(len(q_tokens), 1))
                if q_tokens
                else 0.0
            )
            blended = 0.65 * float(item["_score"]) + 0.35 * overlap
            bounded = round(min(max(blended, 0.0), 0.95), 3)
            reranked.append(
                SourceEvidence(
                    section_title=item["title"],
                    url=item["url"],
                    retrieval_engine="reranker",
                    score=bounded,
                    excerpt=item["text"][:600],
                )
            )

        reranked.sort(key=lambda s: s.score or 0.0, reverse=True)
        return reranked[:top_k]

    @staticmethod
    def _extract_html_text(raw_html: str) -> str:
        soup = BeautifulSoup(raw_html, "html.parser")
        for tag in soup(["script", "style", "noscript", "iframe"]):
            tag.decompose()
        target = soup.select_one("#cs") or soup.body or soup
        text = target.get_text(" ", strip=True) if target else ""
        if not text:
            text = soup.get_text(" ", strip=True)
        return re.sub(r"\s+", " ", text).strip()

    def _save_snapshot(self, raw_html: str) -> None:
        try:
            self.snapshot_path.parent.mkdir(parents=True, exist_ok=True)
            self.snapshot_path.write_text(raw_html, encoding="utf-8")
        except Exception:
            pass

    def _web_bm25_fallback(
        self, query: str, scope: SchemeScope, top_k: int
    ) -> list[SourceEvidence]:
        url = self.settings.tnau_schemes_url
        raw_html = ""
        html_text = ""

        try:
            resp = requests.get(
                url,
                timeout=12,
                headers={"User-Agent": "Mozilla/5.0 (NelKural HybridRAG)"},
            )
            resp.raise_for_status()
            resp.encoding = resp.apparent_encoding or resp.encoding or "utf-8"
            raw_html = resp.text
            html_text = self._extract_html_text(raw_html)
            if html_text:
                self._save_snapshot(raw_html)
        except Exception as exc:
            print(f"[NelKural] Web-BM25 live fetch failed, trying snapshot: {exc}")
            if self.snapshot_path.exists():
                raw_html = self.snapshot_path.read_text(
                    encoding="utf-8", errors="ignore"
                )
                html_text = self._extract_html_text(raw_html)

        if not html_text:
            return []

        chunks = [
            html_text[i : i + 700] for i in range(0, min(len(html_text), 42000), 700)
        ]
        tokenized_chunks = [_tokenize(c) for c in chunks]
        q_tokens = _tokenize(query)
        if not q_tokens or not tokenized_chunks:
            return []

        bm25 = BM25Okapi(tokenized_chunks)
        scores = bm25.get_scores(q_tokens)
        top_indices = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[
            :top_k
        ]

        max_s = max((float(scores[i]) for i in top_indices), default=0.0)
        evidence: list[SourceEvidence] = []

        if max_s > 0.0:
            for rank, idx in enumerate(top_indices, start=1):
                norm = round(min(max(float(scores[idx]) / max_s, 0.05), 0.99), 3)
                evidence.append(
                    SourceEvidence(
                        section_title=f"TNAU Web Fallback #{rank} ({scope})",
                        url=url,
                        retrieval_engine="web_bm25",
                        score=norm,
                        excerpt=chunks[idx][:600],
                    )
                )
            return evidence

        # Deterministic fallback when BM25 scores are all zero on an unusual query
        for rank, chunk in enumerate(chunks[:top_k], start=1):
            evidence.append(
                SourceEvidence(
                    section_title=f"TNAU Web Snapshot #{rank} ({scope})",
                    url=url,
                    retrieval_engine="web_bm25",
                    score=0.05,
                    excerpt=chunk[:600],
                )
            )
        return evidence

    def retrieve(
        self, query: str, scope: SchemeScope = "all", top_k: int = 4
    ) -> tuple[list[SourceEvidence], bool]:
        dense = self._dense_candidates(query=query, scope=scope, k=max(top_k * 2, 6))
        sparse = self._sparse_candidates(query=query, scope=scope, k=max(top_k * 2, 6))
        reranked = self._fuse_and_rerank(
            query=query, candidates=dense + sparse, top_k=top_k
        )

        top_score = max((item.score or 0.0 for item in reranked), default=0.0)
        fallback_used = False

        if not reranked or top_score < self.fallback_score_threshold:
            web_hits = self._web_bm25_fallback(query=query, scope=scope, top_k=top_k)
            if web_hits:
                fallback_used = True
                reranked = (reranked + web_hits)[:top_k]

        return reranked, fallback_used

    def synthesize_answer(
        self,
        query: str,
        evidence: list[SourceEvidence],
        language_hint: LanguageCode = "en",
    ) -> str:
        context_blocks = "\n\n".join(
            f"[{i}] {ev.section_title} ({ev.retrieval_engine}, score={ev.score})\n{ev.excerpt}"
            for i, ev in enumerate(evidence, start=1)
        )
        lang_instruction = {
            "ta": "Respond in natural Tamil (தமிழ்).",
            "tanglish": "Respond in clear Tanglish matching the farmer's style.",
            "en": "Respond in clear, concise English.",
        }.get(language_hint, "Respond in clear English.")

        prompt = (
            "You are NelKural, an assistant for Tamil Nadu paddy farming schemes. "
            "Answer strictly using the provided evidence. Exclude Kerala-only schemes. "
            f"{lang_instruction}\n\n"
            f"Question: {query}\n\n"
            f"Evidence:\n{context_blocks}"
        )
        resp = self.llm.invoke(prompt)
        return str(resp.content).strip()
