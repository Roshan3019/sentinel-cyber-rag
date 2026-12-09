from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Sequence

import httpx
import numpy as np


class Database:
    backend_name = "sqlite"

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
                    workspace_id TEXT NOT NULL DEFAULT 'default',
                    filename TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    media_type TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    char_count INTEGER NOT NULL,
                    chunk_count INTEGER NOT NULL,
                    UNIQUE(workspace_id, sha256)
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
                    workspace_id TEXT NOT NULL DEFAULT 'default',
                    action TEXT NOT NULL,
                    status TEXT NOT NULL,
                    detail TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_chunks_document ON chunks(document_id);
                CREATE INDEX IF NOT EXISTS idx_embeddings_model ON embeddings(model);
                """
            )
            # Lightweight migration for older local SQLite DBs without workspace_id.
            doc_cols = {
                row["name"] for row in db.execute("PRAGMA table_info(documents)").fetchall()
            }
            if "workspace_id" not in doc_cols:
                db.execute(
                    "ALTER TABLE documents ADD COLUMN workspace_id TEXT NOT NULL DEFAULT 'default'"
                )
            audit_cols = {
                row["name"] for row in db.execute("PRAGMA table_info(audit_events)").fetchall()
            }
            if "workspace_id" not in audit_cols:
                db.execute(
                    "ALTER TABLE audit_events ADD COLUMN workspace_id TEXT NOT NULL DEFAULT 'default'"
                )
            db.execute(
                "CREATE INDEX IF NOT EXISTS idx_documents_workspace ON documents(workspace_id)"
            )
        self._initialized = True

    def find_document_by_hash(
        self, digest: str, workspace_id: str = "default"
    ) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute(
                self._document_query()
                + " WHERE d.workspace_id = ? AND d.sha256 = ? GROUP BY d.id",
                (workspace_id, digest),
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
        workspace_id: str = "default",
    ) -> dict[str, Any]:
        created_at = datetime.now(timezone.utc).isoformat()
        with self.connect() as db:
            db.execute(
                """INSERT INTO documents
                   (id, workspace_id, filename, sha256, media_type, created_at, char_count, chunk_count)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    document_id,
                    workspace_id,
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

    def list_documents(self, workspace_id: str = "default") -> list[dict[str, Any]]:
        with self.connect() as db:
            rows = db.execute(
                self._document_query()
                + " WHERE d.workspace_id = ? GROUP BY d.id ORDER BY d.created_at DESC",
                (workspace_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_document(self, document_id: str, workspace_id: str = "default") -> bool:
        with self.connect() as db:
            cursor = db.execute(
                "DELETE FROM documents WHERE id = ? AND workspace_id = ?",
                (document_id, workspace_id),
            )
        return cursor.rowcount > 0

    def get_chunks(
        self, document_ids: list[str] | None = None, workspace_id: str = "default"
    ) -> list[dict[str, Any]]:
        query = """
            SELECT c.id, c.document_id, c.ordinal, c.page, c.section, c.content,
                   d.filename
            FROM chunks c JOIN documents d ON d.id = c.document_id
            WHERE d.workspace_id = ?
        """
        params: list[str] = [workspace_id]
        if document_ids:
            placeholders = ",".join("?" for _ in document_ids)
            query += f" AND c.document_id IN ({placeholders})"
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

    def stats(self, workspace_id: str = "default") -> tuple[int, int]:
        with self.connect() as db:
            documents = db.execute(
                "SELECT COUNT(*) FROM documents WHERE workspace_id = ?", (workspace_id,)
            ).fetchone()[0]
            chunks = db.execute(
                """SELECT COUNT(*) FROM chunks c
                   JOIN documents d ON d.id = c.document_id
                   WHERE d.workspace_id = ?""",
                (workspace_id,),
            ).fetchone()[0]
        return int(documents), int(chunks)

    def audit(
        self,
        action: str,
        status: str,
        detail: dict[str, Any],
        workspace_id: str = "default",
    ) -> None:
        safe_detail = dict(detail)
        with self.connect() as db:
            db.execute(
                "INSERT INTO audit_events(created_at, workspace_id, action, status, detail) VALUES (?, ?, ?, ?, ?)",
                (
                    datetime.now(timezone.utc).isoformat(),
                    workspace_id,
                    action,
                    status,
                    json.dumps(safe_detail, ensure_ascii=False),
                ),
            )


class SupabaseDatabase:
    """Persistent cloud storage via Supabase PostgREST (zero extra binary dependencies)."""

    backend_name = "supabase"

    def __init__(self, url: str, key: str):
        self.base_url = f"{url.rstrip('/')}/rest/v1"
        self.headers = {
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
        self._client = httpx.Client(
            base_url=self.base_url,
            headers=self.headers,
            timeout=20.0,
        )

    def initialize(self) -> None:
        # Schema is managed via supabase/schema.sql in Supabase SQL Editor.
        return None

    def find_document_by_hash(
        self, digest: str, workspace_id: str = "default"
    ) -> dict[str, Any] | None:
        response = self._client.get(
            "/documents",
            params={
                "select": "id,filename,media_type,created_at,char_count,chunk_count",
                "workspace_id": f"eq.{workspace_id}",
                "sha256": f"eq.{digest}",
                "limit": "1",
            },
        )
        response.raise_for_status()
        rows = response.json()
        if not rows:
            return None
        row = rows[0]
        row["embedding_count"] = 0
        return row

    def insert_document(
        self,
        *,
        document_id: str,
        filename: str,
        digest: str,
        media_type: str,
        char_count: int,
        chunks: Sequence[dict[str, Any]],
        workspace_id: str = "default",
    ) -> dict[str, Any]:
        created_at = datetime.now(timezone.utc).isoformat()
        doc_payload = {
            "id": document_id,
            "workspace_id": workspace_id,
            "filename": filename,
            "sha256": digest,
            "media_type": media_type,
            "created_at": created_at,
            "char_count": char_count,
            "chunk_count": len(chunks),
        }
        res = self._client.post(
            "/documents",
            headers={"Prefer": "return=minimal"},
            json=doc_payload,
        )
        res.raise_for_status()

        batch_size = 200
        try:
            for start in range(0, len(chunks), batch_size):
                batch = [
                    {
                        "id": item["id"],
                        "document_id": item["document_id"],
                        "workspace_id": workspace_id,
                        "ordinal": item["ordinal"],
                        "page": item.get("page"),
                        "section": item.get("section"),
                        "content": item["content"],
                    }
                    for item in chunks[start : start + batch_size]
                ]
                chunk_res = self._client.post(
                    "/chunks",
                    headers={"Prefer": "return=minimal"},
                    json=batch,
                )
                chunk_res.raise_for_status()
        except Exception:
            # Roll back document if chunk insertion fails.
            self._client.delete("/documents", params={"id": f"eq.{document_id}"})
            raise

        return {
            "id": document_id,
            "filename": filename,
            "media_type": media_type,
            "created_at": created_at,
            "char_count": char_count,
            "chunk_count": len(chunks),
            "embedding_count": 0,
        }

    def list_documents(self, workspace_id: str = "default") -> list[dict[str, Any]]:
        response = self._client.get(
            "/documents",
            params={
                "select": "id,filename,media_type,created_at,char_count,chunk_count",
                "workspace_id": f"eq.{workspace_id}",
                "order": "created_at.desc",
            },
        )
        response.raise_for_status()
        rows = response.json()
        for row in rows:
            row["embedding_count"] = 0
        return rows

    def delete_document(self, document_id: str, workspace_id: str = "default") -> bool:
        response = self._client.delete(
            "/documents",
            headers={"Prefer": "return=representation"},
            params={
                "id": f"eq.{document_id}",
                "workspace_id": f"eq.{workspace_id}",
            },
        )
        response.raise_for_status()
        return len(response.json()) > 0

    def get_chunks(
        self, document_ids: list[str] | None = None, workspace_id: str = "default"
    ) -> list[dict[str, Any]]:
        docs = self.list_documents(workspace_id=workspace_id)
        filename_map = {doc["id"]: doc["filename"] for doc in docs}
        if not filename_map:
            return []

        params: dict[str, str] = {
            "select": "id,document_id,ordinal,page,section,content",
            "workspace_id": f"eq.{workspace_id}",
            "order": "ordinal.asc",
            "limit": "2000",
        }
        if document_ids:
            filtered = [doc_id for doc_id in document_ids if doc_id in filename_map]
            if not filtered:
                return []
            params["document_id"] = f"in.({','.join(filtered)})"

        response = self._client.get("/chunks", params=params)
        response.raise_for_status()
        chunks = response.json()
        for chunk in chunks:
            chunk["filename"] = filename_map.get(chunk["document_id"], "document")
        return chunks

    def save_embeddings(
        self, model: str, items: Sequence[tuple[str, np.ndarray]]
    ) -> None:
        # Cloud deployments use fast TF-IDF lexical retrieval.
        return None

    def get_embeddings(
        self, model: str, chunk_ids: Sequence[str]
    ) -> dict[str, np.ndarray]:
        return {}

    def stats(self, workspace_id: str = "default") -> tuple[int, int]:
        docs = self.list_documents(workspace_id=workspace_id)
        return len(docs), sum(int(doc.get("chunk_count", 0)) for doc in docs)

    def audit(
        self,
        action: str,
        status: str,
        detail: dict[str, Any],
        workspace_id: str = "default",
    ) -> None:
        try:
            self._client.post(
                "/audit_events",
                headers={"Prefer": "return=minimal"},
                json={
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "workspace_id": workspace_id,
                    "action": action,
                    "status": status,
                    "detail": detail,
                },
            )
        except httpx.HTTPError:
            pass
