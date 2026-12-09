from __future__ import annotations

from dataclasses import dataclass

from .config import Settings, get_settings
from .db import Database
from .labs import LabCatalog
from .llm import OllamaGateway
from .retrieval import HybridRetriever
from .service import RAGService


@dataclass(slots=True)
class ApplicationContainer:
    settings: Settings
    db: Database
    models: OllamaGateway
    retriever: HybridRetriever
    labs: LabCatalog
    rag: RAGService


def build_container(settings: Settings | None = None) -> ApplicationContainer:
    settings = settings or get_settings()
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
