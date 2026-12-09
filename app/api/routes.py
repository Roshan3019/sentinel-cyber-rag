from __future__ import annotations

import re

from fastapi import APIRouter, File, HTTPException, Request, UploadFile

from ..container import ApplicationContainer
from ..labs import LabNotFoundError
from ..models import (
    ChatResponse,
    DocumentSummary,
    HealthResponse,
    IngestResponse,
    LabDetail,
    LabSummary,
    QueryRequest,
)

router = APIRouter(prefix="/api")

_WORKSPACE_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


def container(request: Request) -> ApplicationContainer:
    return request.app.state.container


def get_workspace_id(request: Request) -> str:
    raw = (request.headers.get("X-Workspace-ID") or "").strip()
    if raw and _WORKSPACE_RE.match(raw):
        return raw
    return "default"


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    services = container(request)
    workspace_id = get_workspace_id(request)
    document_count, chunk_count = services.db.stats(workspace_id=workspace_id)
    ollama_ready = await services.models.available()
    return HealthResponse(
        status="ok",
        ollama=ollama_ready,
        llm_provider=services.models.provider,
        storage_backend=services.db.backend_name,
        max_file_mb=services.settings.max_file_mb,
        chat_model=services.models.active_model,
        embedding_provider=services.settings.embedding_provider,
        document_count=document_count,
        chunk_count=chunk_count,
        lab_count=len(services.labs.list()),
    )


@router.get("/documents", response_model=list[DocumentSummary])
async def documents(request: Request) -> list[DocumentSummary]:
    workspace_id = get_workspace_id(request)
    return [
        DocumentSummary(**item)
        for item in container(request).db.list_documents(workspace_id=workspace_id)
    ]


@router.post("/documents", response_model=IngestResponse)
async def upload_documents(
    request: Request, files: list[UploadFile] = File(...)
) -> IngestResponse:
    services = container(request)
    workspace_id = get_workspace_id(request)
    if len(files) > 20:
        raise HTTPException(status_code=400, detail="Upload at most 20 files at once")
    existing_docs, _ = services.db.stats(workspace_id=workspace_id)
    if existing_docs + len(files) > 50:
        raise HTTPException(
            status_code=400,
            detail="Workspace limit reached (max 50 documents). Remove old documents first.",
        )
    items = []
    for uploaded in files:
        data = await uploaded.read(services.settings.max_file_mb * 1024 * 1024 + 1)
        items.append(
            await services.rag.ingest(
                uploaded.filename or "document.txt",
                data,
                workspace_id=workspace_id,
            )
        )
        await uploaded.close()
    return IngestResponse(items=items)


@router.post("/documents/sample", response_model=IngestResponse)
async def load_sample_document(request: Request) -> IngestResponse:
    services = container(request)
    workspace_id = get_workspace_id(request)
    item = await services.rag.ingest_sample(workspace_id=workspace_id)
    return IngestResponse(items=[item])


@router.delete("/documents/{document_id}")
async def delete_document(request: Request, document_id: str) -> dict[str, bool]:
    services = container(request)
    workspace_id = get_workspace_id(request)
    deleted = services.db.delete_document(document_id, workspace_id=workspace_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Document not found")
    services.retriever.invalidate_cache()
    services.db.audit(
        "delete",
        "success",
        {"document_id": document_id},
        workspace_id=workspace_id,
    )
    return {"deleted": True}


@router.post("/chat", response_model=ChatResponse)
async def chat(request: Request, query: QueryRequest) -> ChatResponse:
    workspace_id = get_workspace_id(request)
    return await container(request).rag.query(query, workspace_id=workspace_id)


@router.get("/labs", response_model=list[LabSummary])
async def list_labs(request: Request) -> list[LabSummary]:
    return container(request).labs.list()


@router.get("/labs/{lab_id}", response_model=LabDetail)
async def get_lab(request: Request, lab_id: str) -> LabDetail:
    try:
        return container(request).labs.get(lab_id)
    except LabNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Lab not found") from exc
