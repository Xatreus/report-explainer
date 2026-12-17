"""Persistent multi-document vector store with hybrid retrieval and reranking."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from document_pipeline import chunk_page_records
from report_utils import normalize_text, retrieve_chunks


class DocumentStore:
    """SQLite-backed document store with local embeddings and cross-encoder reranking."""

    def __init__(
        self, db_path="data/report_explainer.db", embedding_model=None, reranker=None
    ):
        self.db_path = str(db_path)
        self.memory = self.db_path == ":memory:"
        if self.memory:
            self.db_path = f"file:{uuid4().hex}?mode=memory&cache=shared"
            self.anchor = sqlite3.connect(
                self.db_path, uri=True, check_same_thread=False
            )
        else:
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.semantic = (
            embedding_model is not None
            or os.getenv("SEMANTIC_SEARCH", "").lower() == "true"
        )
        self.model_name = (
            os.getenv("EMBEDDING_MODEL") or "sentence-transformers/all-MiniLM-L6-v2"
        )
        self._embedding_model = embedding_model
        self._reranker = reranker
        self._initialize()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.db_path, uri=self.memory)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self):
        with self._connect() as db:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("""CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY, file_name TEXT NOT NULL, sha256 TEXT NOT NULL UNIQUE,
                text TEXT NOT NULL, uploaded_at TEXT NOT NULL, analysis_json TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS chunks (
                id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                chunk_index INTEGER NOT NULL, text TEXT NOT NULL, embedding_json TEXT NOT NULL,
                page_start INTEGER, page_end INTEGER, extraction TEXT NOT NULL DEFAULT 'text')""")
            if "model" not in {
                r["name"] for r in db.execute("PRAGMA table_info(documents)")
            }:
                db.execute("ALTER TABLE documents ADD COLUMN model TEXT")
            columns = {
                row["name"]
                for row in db.execute("PRAGMA table_info(chunks)").fetchall()
            }
            for name, declaration in (
                ("page_start", "INTEGER"),
                ("page_end", "INTEGER"),
                ("extraction", "TEXT NOT NULL DEFAULT 'text'"),
            ):
                if name not in columns:
                    db.execute(f"ALTER TABLE chunks ADD COLUMN {name} {declaration}")
            db.execute(
                "CREATE INDEX IF NOT EXISTS idx_chunks_document ON chunks(document_id)"
            )

    def _embedder(self):
        if self._embedding_model is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:
                raise RuntimeError(
                    "Semantic search requires sentence-transformers; install requirements-ml.txt."
                ) from exc
            self._embedding_model = SentenceTransformer(self.model_name)
        return self._embedding_model

    def _cross_encoder(self):
        if self._reranker is None:
            try:
                from sentence_transformers import CrossEncoder
            except ImportError as exc:
                raise RuntimeError(
                    "Reranking requires sentence-transformers; install requirements-ml.txt."
                ) from exc
            name = os.getenv("RERANKER_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
            self._reranker = CrossEncoder(name)
        return self._reranker

    @staticmethod
    def _vector(value):
        return [
            float(x) for x in (value.tolist() if hasattr(value, "tolist") else value)
        ]

    def ingest(self, file_name, text, pages=None, batch_size=32):
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1.")
        normalized = normalize_text(text)
        if not normalized:
            raise ValueError("The document contains no extractable text.")
        identity = (
            "pdf\\0" + json.dumps([(p["page"], p["text"]) for p in pages])
            if pages
            else normalized
        )
        digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        with self._connect() as db:
            old = db.execute(
                "SELECT id, file_name FROM documents WHERE sha256=?", (digest,)
            ).fetchone()
            if old:
                return {
                    "id": old["id"],
                    "file_name": old["file_name"],
                    "duplicate": True,
                    "chunks": 0,
                }
        pieces = chunk_page_records(pages or [{"page": None, "text": normalized}])
        if not pieces:
            raise ValueError("The document produced no searchable chunks.")
        vectors = []
        if self.semantic:
            try:
                for start in range(0, len(pieces), batch_size):
                    batch = pieces[start : start + batch_size]
                    vectors.extend(
                        self._embedder().encode(
                            [p["text"] for p in batch], normalize_embeddings=True
                        )
                    )
            except (ImportError, RuntimeError, OSError, ValueError):
                vectors = []
        model = self.model_name if vectors and len(vectors) == len(pieces) else None
        if not model:
            vectors = [[] for _ in pieces]
        doc_id = digest[:16]
        with self._connect() as db:
            cursor = db.execute(
                "INSERT INTO documents (id,file_name,sha256,text,uploaded_at,model) VALUES (?,?,?,?,?,?) ON CONFLICT(sha256) DO NOTHING",
                (
                    doc_id,
                    file_name,
                    digest,
                    normalized,
                    datetime.now(UTC).isoformat(),
                    model,
                ),
            )
            if not cursor.rowcount:
                old = db.execute(
                    "SELECT id,file_name FROM documents WHERE sha256=?", (digest,)
                ).fetchone()
                return {**dict(old), "duplicate": True, "chunks": 0}
            for index, (piece, vector) in enumerate(zip(pieces, vectors)):
                db.execute(
                    "INSERT INTO chunks (id,document_id,chunk_index,text,embedding_json,page_start,page_end,extraction) VALUES (?,?,?,?,?,?,?,?)",
                    (
                        f"{doc_id}:S{index + 1}",
                        doc_id,
                        index,
                        piece["text"],
                        json.dumps(self._vector(vector)),
                        piece.get("page_start"),
                        piece.get("page_end"),
                        piece.get("extraction", "text"),
                    ),
                )
        return {
            "id": doc_id,
            "file_name": file_name,
            "duplicate": False,
            "chunks": len(pieces),
        }

    def list_documents(self):
        with self._connect() as db:
            rows = db.execute("""SELECT d.id,d.file_name,d.model,d.uploaded_at,length(d.text) AS characters,
                (SELECT COUNT(*) FROM chunks c WHERE c.document_id=d.id) AS chunks,d.analysis_json
                FROM documents d ORDER BY d.uploaded_at DESC""").fetchall()
        return [dict(row) for row in rows]

    def get_document(self, doc_id):
        with self._connect() as db:
            row = db.execute(
                "SELECT id,file_name,text,uploaded_at,analysis_json FROM documents WHERE id=?",
                (doc_id,),
            ).fetchone()
        return dict(row) if row else None

    def delete_document(self, doc_id):
        with self._connect() as db:
            db.execute("PRAGMA foreign_keys = ON")
            cursor = db.execute("DELETE FROM documents WHERE id=?", (doc_id,))
            return cursor.rowcount > 0

    def save_analysis(self, doc_id, analysis):
        with self._connect() as db:
            db.execute(
                "UPDATE documents SET analysis_json=? WHERE id=?",
                (json.dumps(analysis, ensure_ascii=False), doc_id),
            )

    def passages(self, document_ids=None, *, embeddings=False):
        if document_ids is not None and not document_ids:
            return []
        where = (
            ""
            if document_ids is None
            else " WHERE c.document_id IN (" + ",".join("?" for _ in document_ids) + ")"
        )
        extra = ",c.embedding_json,d.model" if embeddings else ""
        with self._connect() as db:
            rows = db.execute(
                "SELECT c.id,c.document_id,c.text,c.page_start,c.page_end,c.extraction,d.file_name"
                + extra
                + " FROM chunks c JOIN documents d ON d.id=c.document_id"
                + where
                + " ORDER BY c.document_id,c.chunk_index",
                document_ids or [],
            ).fetchall()
        return [dict(r) for r in rows]

    def search(self, query, top_k=6, document_ids=None, rerank=True):
        if not query.strip() or top_k < 1:
            return []
        rows = self.passages(document_ids, embeddings=True)
        return self.rank(rows, query, top_k, rerank)

    def rank(self, rows, query, top_k, rerank=False):
        import math

        if not rows:
            return []
        lexical = retrieve_chunks(query, rows, len(rows))
        vectors = {}
        if self.semantic and any(r.get("model") == self.model_name for r in rows):
            try:
                q = self._vector(
                    self._embedder().encode([query], normalize_embeddings=True)[0]
                )
                for row in rows:
                    if row.get("model") != self.model_name:
                        continue
                    vector = json.loads(row["embedding_json"])
                    if len(q) != len(vector):
                        continue
                    score = sum(a * b for a, b in zip(q, vector)) / (
                        math.hypot(*q) * math.hypot(*vector) or 1
                    )
                    if score >= 0.25:
                        vectors[row["id"]] = score
            except (ImportError, RuntimeError, OSError, ValueError):
                vectors = {}
        fused = {}
        for ranking in (
            [r["id"] for r in lexical],
            sorted(vectors, key=vectors.get, reverse=True),
        ):
            for rank, cid in enumerate(ranking, 1):
                fused[cid] = fused.get(cid, 0.0) + 1 / (60 + rank)
        by_id = {row["id"]: row for row in rows}
        results = []
        for cid in sorted(fused, key=fused.get, reverse=True)[: max(top_k * 4, 12)]:
            item = dict(by_id[cid])
            item.pop("embedding_json", None)
            item.pop("model", None)
            results.append(
                dict(item, vector_score=vectors.get(cid, 0), hybrid_score=fused[cid])
            )
        if rerank and results:
            try:
                scores = self._cross_encoder().predict(
                    [(query, item["text"]) for item in results]
                )
                for item, score in zip(results, scores, strict=True):
                    item["rerank_score"] = float(score)
                results.sort(key=lambda item: item["rerank_score"], reverse=True)
            except (ImportError, RuntimeError, OSError, ValueError):
                pass
        return results[:top_k]
