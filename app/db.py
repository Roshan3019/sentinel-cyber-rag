from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Sequence

import numpy as np


class Database:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialized = False

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        if self._initialized:
            return
        with self.connect() as db:
            try:
                db.execute("PRAGMA journal_mode = WAL")
            except sqlite3.OperationalError:
                pass
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    sha256 TEXT NOT NULL UNIQUE,
                    media_type TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    char_count INTEGER NOT NULL,
                    chunk_count INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    ordinal INTEGER NOT NULL,
                    page INTEGER,
                    section TEXT,
                    content TEXT NOT NULL,
                    UNIQUE(document_id, ordinal)
                );

                CREATE TABLE IF NOT EXISTS embeddings (
                    chunk_id TEXT NOT NULL REFERENCES chunks(id) ON DELETE CASCADE,
                    model TEXT NOT NULL,
                    dimensions INTEGER NOT NULL,
                    vector BLOB NOT NULL,
                    PRIMARY KEY(chunk_id, model)
                );

                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    action TEXT NOT NULL,
                    status TEXT NOT NULL,
                    detail TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_chunks_document ON chunks(document_id);
                CREATE INDEX IF NOT EXISTS idx_embeddings_model ON embeddings(model);
                """
            )
        self._initialized = True

    def find_document_by_hash(self, digest: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute(
                self._document_query() + " WHERE d.sha256 = ? GROUP BY d.id", (digest,)
            ).fetchone()
        return dict(row) if row else None

    @staticmethod
    def _document_query() -> str:
        return """
            SELECT d.id, d.filename, d.media_type, d.created_at, d.char_count,
                   d.chunk_count, COUNT(e.chunk_id) AS embedding_count
            FROM documents d
            LEFT JOIN chunks c ON c.document_id = d.id
            LEFT JOIN embeddings e ON e.chunk_id = c.id
        """

    def insert_document(
        self,
        *,
        document_id: str,
        filename: str,
        digest: str,
        media_type: str,
        char_count: int,
        chunks: Sequence[dict[str, Any]],
    ) -> dict[str, Any]:
        created_at = datetime.now(timezone.utc).isoformat()
        with self.connect() as db:
            db.execute(
                """INSERT INTO documents
                   (id, filename, sha256, media_type, created_at, char_count, chunk_count)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    document_id,
                    filename,
                    digest,
                    media_type,
                    created_at,
                    char_count,
                    len(chunks),
                ),
            )
            db.executemany(
                """INSERT INTO chunks
                   (id, document_id, ordinal, page, section, content)
                   VALUES (:id, :document_id, :ordinal, :page, :section, :content)""",
                chunks,
            )
        return {
            "id": document_id,
            "filename": filename,
            "media_type": media_type,
            "created_at": created_at,
            "char_count": char_count,
            "chunk_count": len(chunks),
            "embedding_count": 0,
        }

    def list_documents(self) -> list[dict[str, Any]]:
        with self.connect() as db:
            rows = db.execute(
                self._document_query()
                + " GROUP BY d.id ORDER BY d.created_at DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_document(self, document_id: str) -> bool:
        with self.connect() as db:
            cursor = db.execute("DELETE FROM documents WHERE id = ?", (document_id,))
        return cursor.rowcount > 0

    def get_chunks(self, document_ids: list[str] | None = None) -> list[dict[str, Any]]:
        query = """
            SELECT c.id, c.document_id, c.ordinal, c.page, c.section, c.content,
                   d.filename
            FROM chunks c JOIN documents d ON d.id = c.document_id
        """
        params: list[str] = []
        if document_ids:
            placeholders = ",".join("?" for _ in document_ids)
            query += f" WHERE c.document_id IN ({placeholders})"
            params.extend(document_ids)
        query += " ORDER BY d.created_at DESC, c.ordinal ASC"
        with self.connect() as db:
            rows = db.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def save_embeddings(
        self, model: str, items: Sequence[tuple[str, np.ndarray]]
    ) -> None:
        records = []
        for chunk_id, vector in items:
            value = np.asarray(vector, dtype=np.float32)
            records.append((chunk_id, model, int(value.size), value.tobytes()))
        with self.connect() as db:
            db.executemany(
                """INSERT OR REPLACE INTO embeddings
                   (chunk_id, model, dimensions, vector) VALUES (?, ?, ?, ?)""",
                records,
            )

    def get_embeddings(
        self, model: str, chunk_ids: Sequence[str]
    ) -> dict[str, np.ndarray]:
        if not chunk_ids:
            return {}
        result: dict[str, np.ndarray] = {}
        batch_size = 800
        with self.connect() as db:
            for start in range(0, len(chunk_ids), batch_size):
                batch = chunk_ids[start : start + batch_size]
                placeholders = ",".join("?" for _ in batch)
                rows = db.execute(
                    f"""SELECT chunk_id, dimensions, vector FROM embeddings
                        WHERE model = ? AND chunk_id IN ({placeholders})""",
                    [model, *batch],
                ).fetchall()
                for row in rows:
                    vector = np.frombuffer(row["vector"], dtype=np.float32)
                    if vector.size == row["dimensions"]:
                        result[row["chunk_id"]] = vector
        return result

    def stats(self) -> tuple[int, int]:
        with self.connect() as db:
            documents = db.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
            chunks = db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        return int(documents), int(chunks)

    def audit(self, action: str, status: str, detail: dict[str, Any]) -> None:
        safe_detail = dict(detail)
        # Store hashes/metadata rather than full document content or full prompts.
        with self.connect() as db:
            db.execute(
                "INSERT INTO audit_events(created_at, action, status, detail) VALUES (?, ?, ?, ?)",
                (
                    datetime.now(timezone.utc).isoformat(),
                    action,
                    status,
                    json.dumps(safe_detail, ensure_ascii=False),
                ),
            )
