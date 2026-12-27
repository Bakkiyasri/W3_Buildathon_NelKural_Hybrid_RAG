import json
import math
import re
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup
from langchain_core.documents import Document
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.vectorstores import FAISS
from rank_bm25 import BM25Okapi

from app.config import get_settings
from app.models.schemas import SchemeScope, SourceEvidence
from app.services.scheme_parser import ParsedScheme


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9\u0b80-\u0bff%₹]+", text.lower())


class HybridRAGService:
    """FAISS (text-embedding-3-small) + BM25 + Rerank + conditional BM25 web fallback."""

    def __init__(self, index_dir: str | None = None) -> None:
        self.settings = get_settings()
        self.index_dir = Path(index_dir or self.settings.faiss_index_dir)
        self.corpus_path = Path("data/processed/rag_chunks.json")

        self.embeddings = OpenAIEmbeddings(
            model=self.settings.openai_embedding_model,
            api_key=self.settings.openai_api_key or None,
        )
        self.llm = ChatOpenAI(
            model=self.settings.openai_chat_model,
            temperature=0.1,
            api_key=self.settings.openai_api_key or None,
        )

        self.vectorstore: FAISS | None = None
        self.chunks: list[dict[str, Any]] = []
        self.bm25: BM25Okapi | None = None

    def _schemes_to_documents(self, schemes: list[ParsedScheme]) -> list[Document]:
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=700,
            chunk_overlap=120,
            separators=["\n\n", "\n", ". ", " "],
        )
        docs: list[Document] = []
        for s in schemes:
            if s.is_kerala_excluded:
                continue
            text = (
                f"Scheme: {s.title}\n"
                f"Category: {s.category}\n"
                f"Scope: {s.scope}\n"
                f"Summary: {s.summary}\n"
                f"Benefits: {'; '.join(s.benefits_and_subsidies)}\n"
                f"Eligibility: {'; '.join(s.eligibility_conditions)}\n"
                f"Officers: Village={s.officers.village_level}, "
                f"Block={s.officers.block_level}, District={s.officers.district_level}"
            )
            for piece in splitter.split_text(text):
                docs.append(
                    Document(
                        page_content=piece,
                        metadata={
                            "scheme_id": s.scheme_id,
                            "title": s.title,
                            "category": s.category,
                            "scope": s.scope,
                            "url": s.anchor_url,
                            "tracing_enabled": s.action_properties.tracing_enabled,
                            "guardrails_checked": True,
                            "deepeval_ready": s.action_properties.deepeval_ready,
                        },
                    )
                )
        return docs

    def build_index(self, schemes: list[ParsedScheme]) -> int:
        docs = self._schemes_to_documents(schemes)
        if not docs:
            raise ValueError("No TN-applicable scheme documents available to index.")

        self.vectorstore = FAISS.from_documents(docs, self.embeddings)
        self.index_dir.mkdir(parents=True, exist_ok=True)
        self.vectorstore.save_local(str(self.index_dir))

        self.chunks = [{"text": d.page_content, "metadata": d.metadata} for d in docs]
        self.corpus_path.parent.mkdir(parents=True, exist_ok=True)
        self.corpus_path.write_text(
            json.dumps(self.chunks, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        self.bm25 = BM25Okapi([_tokenize(c["text"]) for c in self.chunks])
        return len(self.chunks)

    def load_index(self) -> bool:
        faiss_file = self.index_dir / "index.faiss"
        if not (faiss_file.is_file() and self.corpus_path.is_file()):
            return False
        self.vectorstore = FAISS.load_local(
            str(self.index_dir),
            self.embeddings,
            allow_dangerous_deserialization=True,
        )
        self.chunks = json.loads(self.corpus_path.read_text(encoding="utf-8"))
        self.bm25 = BM25Okapi([_tokenize(c["text"]) for c in self.chunks])
        return True

    def _web_bm25_fallback(self, query: str, top_k: int = 3) -> list[SourceEvidence]:
        """Fetch public web snippets and rank them with BM25 when local confidence is low."""
        try:
            resp = requests.get(
                "https://html.duckduckgo.com/html/",
                params={"q": f"TNAU paddy scheme Tamil Nadu {query}"},
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=8,
            )
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")
            candidates: list[tuple[str, str, str]] = []
            for res in soup.select(".result")[:8]:
                link = res.select_one(".result__a")
                snippet = res.select_one(".result__snippet")
                if link and snippet:
                    title = link.get_text(" ", strip=True)
                    url = link.get("href", self.settings.tnau_schemes_url)
                    text = snippet.get_text(" ", strip=True)
                    if "kerala" not in f"{title} {text}".lower():
                        candidates.append((title, url, text))
            if not candidates:
                return []

            bm25 = BM25Okapi([_tokenize(f"{t} {tx}") for t, _, tx in candidates])
            scores = bm25.get_scores(_tokenize(query))
            ranked = sorted(
                zip(candidates, scores),
                key=lambda pair: pair[1],
                reverse=True,
            )[:top_k]

            return [
                SourceEvidence(
                    section_title=title[:120],
                    url=url,
                    retrieval_engine="web_bm25_fallback",
                    score=round(float(score), 4),
                    excerpt=text[:350],
                )
                for (title, url, text), score in ranked
            ]
        except Exception:
            return []

    def retrieve(
        self,
        query: str,
        scope: SchemeScope = "all",
        top_k: int = 5,
        fallback_threshold: float = 0.28,
    ) -> tuple[list[SourceEvidence], bool]:
        if self.vectorstore is None or self.bm25 is None:
            if not self.load_index():
                return [], False

        def scope_ok(meta: dict[str, Any]) -> bool:
            if scope == "all":
                return True
            doc_scope = meta.get("scope", "all")
            return doc_scope in (scope, "all")

        # 1. Dense FAISS retrieval
        dense_hits = self.vectorstore.similarity_search_with_score(query, k=top_k * 2)
        rrf_scores: dict[str, float] = {}
        payload_map: dict[str, tuple[str, dict[str, Any]]] = {}

        for rank, (doc, distance) in enumerate(dense_hits, start=1):
            if not scope_ok(doc.metadata):
                continue
            key = f"{doc.metadata.get('scheme_id')}::{doc.page_content[:60]}"
            rrf_scores[key] = rrf_scores.get(key, 0.0) + 1.0 / (60 + rank)
            payload_map[key] = (doc.page_content, doc.metadata)

        # 2. Sparse BM25 retrieval
        q_tokens = _tokenize(query)
        bm25_scores = self.bm25.get_scores(q_tokens)
        bm25_indices = sorted(
            range(len(self.chunks)),
            key=lambda i: bm25_scores[i],
            reverse=True,
        )[: top_k * 2]

        for rank, idx in enumerate(bm25_indices, start=1):
            item = self.chunks[idx]
            meta = item["metadata"]
            if not scope_ok(meta):
                continue
            key = f"{meta.get('scheme_id')}::{item['text'][:60]}"
            rrf_scores[key] = rrf_scores.get(key, 0.0) + 1.0 / (60 + rank)
            payload_map[key] = (item["text"], meta)

        fused_keys = sorted(
            rrf_scores.keys(), key=lambda k: rrf_scores[k], reverse=True
        )[:top_k]

        # 3. LLM Reranker (score 0-10 via gpt-4o-mini)
        reranked: list[tuple[float, str, dict[str, Any]]] = []
        for key in fused_keys:
            text, meta = payload_map[key]
            prompt = (
                f"Score relevance from 0 to 10 for answering this Tamil Nadu paddy scheme query.\n"
                f"Query: {query}\nPassage: {text[:450]}\nReply with a single number."
            )
            try:
                raw = self.llm.invoke(prompt).content
                match = re.search(r"\d+(\.\d+)?", str(raw))
                score = (
                    min(10.0, max(0.0, float(match.group(0)))) / 10.0
                    if match
                    else rrf_scores[key]
                )
            except Exception:
                score = rrf_scores[key]
            reranked.append((score, text, meta))

        reranked.sort(key=lambda item: item[0], reverse=True)
        evidence = [
            SourceEvidence(
                section_title=meta.get("title", "TNAU Paddy Scheme"),
                url=meta.get("url", self.settings.tnau_schemes_url),
                retrieval_engine="reranker",
                score=round(score, 4),
                excerpt=text[:380],
            )
            for score, text, meta in reranked
        ]

        # 4. Conditional BM25 web fallback if relevance is low
        top_score = (
            evidence[0].score if (evidence and evidence[0].score is not None) else 0.0
        )
        fallback_used = False
        if top_score < fallback_threshold:
            web_hits = self._web_bm25_fallback(query, top_k=3)
            if web_hits:
                fallback_used = True
                evidence = (evidence + web_hits)[: top_k + 2]

        return evidence, fallback_used

    def synthesize_answer(
        self,
        query: str,
        evidence: list[SourceEvidence],
        language_hint: str = "en",
    ) -> str:
        context = "\n\n".join(
            f"[{e.retrieval_engine} | {e.section_title}] {e.excerpt}" for e in evidence
        )
        system_msg = (
            "You are NelKural ('The voice of Paddy'), a grounded assistant for Tamil Nadu paddy schemes. "
            "Use ONLY the provided evidence. Never recommend Kerala-specific schemes. "
            f"Respond matching the user's language style ({language_hint}: English, Tamil, or Tanglish)."
        )
        prompt = f"Context:\n{context}\n\nQuestion: {query}\nAnswer:"
        resp = self.llm.invoke([("system", system_msg), ("human", prompt)])
        return str(resp.content)
