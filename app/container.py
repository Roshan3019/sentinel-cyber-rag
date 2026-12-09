from __future__ import annotations

from dataclasses import dataclass

from .config import Settings, get_settings
from .db import Database, SupabaseDatabase
from .labs import LabCatalog
from .llm import OllamaGateway
from .retrieval import HybridRetriever
from .service import RAGService


@dataclass(slots=True)
class ApplicationContainer:
    settings: Settings
    db: Database | SupabaseDatabase
    models: OllamaGateway
    retriever: HybridRetriever
    labs: LabCatalog
    rag: RAGService


def build_container(settings: Settings | None = None) -> ApplicationContainer:
    settings = settings or get_settings()
    if settings.resolved_storage_backend == "supabase":
        db: Database | SupabaseDatabase = SupabaseDatabase(
            settings.supabase_url, settings.supabase_key
        )
    else:
        db = Database(settings.database_path)
    models = OllamaGateway(settings)
    retriever = HybridRetriever(db, models, settings)
    labs = LabCatalog(settings.labs_dir, enabled=settings.enable_labs)
    rag = RAGService(db, retriever, models, settings, labs)
    return ApplicationContainer(
        settings=settings,
        db=db,
        models=models,
        retriever=retriever,
        labs=labs,
        rag=rag,
    )
