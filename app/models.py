from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator


QueryMode = Literal["defensive", "education_lab"]


class QueryRequest(BaseModel):
    question: str = Field(min_length=2, max_length=4000)
    top_k: int | None = Field(default=None, ge=1, le=20)
    document_ids: list[str] | None = None
    mode: QueryMode = "defensive"
    lab_id: str | None = Field(default=None, max_length=100)
    scope_acknowledged: bool = False

    @model_validator(mode="after")
    def validate_lab_context(self) -> "QueryRequest":
        if self.mode == "defensive" and self.lab_id:
            raise ValueError("lab_id is only valid in education_lab mode")
        return self


class Citation(BaseModel):
    source_id: str
    document_id: str
    chunk_id: str
    filename: str
    page: int | None = None
    section: str | None = None
    score: float
    excerpt: str


class ChatResponse(BaseModel):
    answer: str
    citations: list[Citation]
    safety: Literal["allowed", "blocked"]
    safety_reason: str | None = None
    model: str
    retrieval_mode: str
    mode: QueryMode = "defensive"
    latency_ms: int


class DocumentSummary(BaseModel):
    id: str
    filename: str
    media_type: str
    created_at: str
    char_count: int
    chunk_count: int
    embedding_count: int = 0


class IngestItem(BaseModel):
    filename: str
    status: Literal["indexed", "duplicate", "error"]
    document: DocumentSummary | None = None
    message: str | None = None


class IngestResponse(BaseModel):
    items: list[IngestItem]


class HealthResponse(BaseModel):
    status: str
    ollama: bool
    llm_provider: str = "ollama"
    storage_backend: str = "sqlite"
    max_file_mb: int = 20
    chat_model: str
    embedding_provider: str
    document_count: int
    chunk_count: int
    lab_count: int = 0


class LabCommand(BaseModel):
    label: str
    command: str
    shell: Literal["bash", "powershell", "python", "text"] = "bash"
    explanation: str


class LabStep(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9-]+$")
    phase: Literal["prepare", "simulate", "observe", "detect", "defend", "validate", "cleanup"]
    title: str
    description: str
    commands: list[LabCommand] = Field(default_factory=list)
    expected: list[str] = Field(default_factory=list)
    safety_note: str | None = None


class LabScope(BaseModel):
    environment: str
    allowed_targets: list[str]
    prohibited: list[str]
    data_classification: str = "synthetic"


class LabNode(BaseModel):
    id: str
    label: str
    kind: Literal["operator", "service", "telemetry", "detector"]


class LabConnection(BaseModel):
    source: str
    target: str
    label: str


class LabDetail(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9-]+$")
    title: str
    summary: str
    category: str
    difficulty: Literal["beginner", "intermediate", "advanced"]
    duration_minutes: int = Field(ge=5, le=480)
    status: Literal["reviewed", "draft", "deprecated"] = "reviewed"
    mode: Literal["attack-and-defense", "defense", "forensics"]
    risk: Literal["controlled", "low"] = "controlled"
    mitre: list[str] = Field(default_factory=list)
    learning_objectives: list[str]
    requirements: list[str]
    scope: LabScope
    topology: list[LabNode]
    connections: list[LabConnection]
    steps: list[LabStep]
    defensive_takeaways: list[str]
    workspace_path: str = ""


class LabSummary(BaseModel):
    id: str
    title: str
    summary: str
    category: str
    difficulty: str
    duration_minutes: int
    mode: str
    risk: str
    mitre: list[str]
    step_count: int

    @classmethod
    def from_detail(cls, lab: LabDetail) -> "LabSummary":
        return cls(
            id=lab.id,
            title=lab.title,
            summary=lab.summary,
            category=lab.category,
            difficulty=lab.difficulty,
            duration_minutes=lab.duration_minutes,
            mode=lab.mode,
            risk=lab.risk,
            mitre=lab.mitre,
            step_count=len(lab.steps),
        )
