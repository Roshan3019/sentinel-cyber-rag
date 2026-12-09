from __future__ import annotations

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


def container(request: Request) -> ApplicationContainer:
    return request.app.state.container


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    services = container(request)
    document_count, chunk_count = services.db.stats()
    ollama_ready = await services.models.available()
    return HealthResponse(
        status="ok",
        ollama=ollama_ready,
        llm_provider=services.models.provider,
        chat_model=services.models.active_model,
        embedding_provider=services.settings.embedding_provider,
        document_count=document_count,
        chunk_count=chunk_count,
        lab_count=len(services.labs.list()),
    )


@router.get("/documents", response_model=list[DocumentSummary])
async def documents(request: Request) -> list[DocumentSummary]:
    return [DocumentSummary(**item) for item in container(request).db.list_documents()]


@router.post("/documents", response_model=IngestResponse)
async def upload_documents(
    request: Request, files: list[UploadFile] = File(...)
) -> IngestResponse:
    services = container(request)
    if len(files) > 20:
        raise HTTPException(status_code=400, detail="Upload at most 20 files at once")
    items = []
    for uploaded in files:
        data = await uploaded.read(services.settings.max_file_mb * 1024 * 1024 + 1)
        items.append(await services.rag.ingest(uploaded.filename or "document.txt", data))
        await uploaded.close()
    return IngestResponse(items=items)


@router.post("/documents/sample", response_model=IngestResponse)
async def load_sample_document(request: Request) -> IngestResponse:
    services = container(request)
    item = await services.rag.ingest_sample()
    return IngestResponse(items=[item])


@router.delete("/documents/{document_id}")
async def delete_document(request: Request, document_id: str) -> dict[str, bool]:
    services = container(request)
    deleted = services.db.delete_document(document_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Document not found")
    services.retriever.invalidate_cache()
    services.db.audit("delete", "success", {"document_id": document_id})
    return {"deleted": True}


@router.post("/chat", response_model=ChatResponse)
async def chat(request: Request, query: QueryRequest) -> ChatResponse:
    return await container(request).rag.query(query)


@router.get("/labs", response_model=list[LabSummary])
async def list_labs(request: Request) -> list[LabSummary]:
    return container(request).labs.list()


@router.get("/labs/{lab_id}", response_model=LabDetail)
async def get_lab(request: Request, lab_id: str) -> LabDetail:
    try:
        return container(request).labs.get(lab_id)
    except LabNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Lab not found") from exc
