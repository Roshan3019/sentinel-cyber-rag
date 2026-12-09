from __future__ import annotations

import hashlib
import time
import uuid
from pathlib import Path
from typing import Any

from .chunking import chunk_segments
from .config import Settings
from .db import Database
from .labs import LabCatalog, LabNotFoundError
from .llm import LocalModelUnavailable, OllamaGateway
from .models import ChatResponse, Citation, DocumentSummary, IngestItem, QueryRequest
from .parsers import DocumentParseError, parse_document
from .retrieval import HybridRetriever
from .safety import assess_query


class RAGService:
    def __init__(
        self,
        db: Database,
        retriever: HybridRetriever,
        models: OllamaGateway,
        settings: Settings,
        labs: LabCatalog,
    ):
        self.db = db
        self.retriever = retriever
        self.models = models
        self.settings = settings
        self.labs = labs

    async def ingest(
        self, filename: str, data: bytes, *, workspace_id: str = "default"
    ) -> IngestItem:
        safe_name = Path(filename or "document.txt").name[:255]
        if not data:
            return IngestItem(filename=safe_name, status="error", message="The file is empty")
        if len(data) > self.settings.max_file_mb * 1024 * 1024:
            return IngestItem(
                filename=safe_name,
                status="error",
                message=f"File exceeds the {self.settings.max_file_mb} MB limit",
            )

        digest = hashlib.sha256(data).hexdigest()
        duplicate = self.db.find_document_by_hash(digest, workspace_id=workspace_id)
        if duplicate:
            return IngestItem(
                filename=safe_name,
                status="duplicate",
                document=DocumentSummary(**duplicate),
                message="This exact file is already indexed",
            )

        try:
            parsed = parse_document(safe_name, data)
            pieces = chunk_segments(
                parsed.segments,
                chunk_size=self.settings.chunk_size,
                overlap=self.settings.chunk_overlap,
            )
            if not pieces:
                raise DocumentParseError("No chunks could be created from the document")
        except DocumentParseError as exc:
            return IngestItem(filename=safe_name, status="error", message=str(exc))

        document_id = str(uuid.uuid4())
        chunk_records = [
            {
                "id": str(uuid.uuid4()),
                "document_id": document_id,
                "ordinal": chunk.ordinal,
                "page": chunk.page,
                "section": chunk.section,
                "content": chunk.text,
            }
            for chunk in pieces
        ]
        document = self.db.insert_document(
            document_id=document_id,
            filename=safe_name,
            digest=digest,
            media_type=parsed.media_type,
            char_count=parsed.char_count,
            chunks=chunk_records,
            workspace_id=workspace_id,
        )

        semantic_indexed = await self.retriever.index_chunks(chunk_records)
        if semantic_indexed:
            document["embedding_count"] = len(chunk_records)
            message = "Indexed with semantic and lexical retrieval"
        elif self.settings.embedding_provider == "ollama" and self.models.provider == "ollama":
            message = "Indexed with TF-IDF fallback; start Ollama to enable semantic retrieval"
        else:
            message = "Indexed with TF-IDF lexical retrieval"

        self.db.audit(
            "ingest",
            "success",
            {"document_id": document_id, "sha256": digest, "chunks": len(pieces)},
            workspace_id=workspace_id,
        )
        return IngestItem(
            filename=safe_name,
            status="indexed",
            document=DocumentSummary(**document),
            message=message,
        )

    async def query(
        self, request: QueryRequest, *, workspace_id: str = "default"
    ) -> ChatResponse:
        started = time.perf_counter()
        query_fingerprint = hashlib.sha256(request.question.encode()).hexdigest()[:16]
        lab_title: str | None = None
        lab_sources: list[dict[str, Any]] = []

        if request.mode == "education_lab" and request.lab_id:
            try:
                lab = self.labs.get(request.lab_id)
                lab_title = lab.title
                lab_sources = self.labs.relevant_evidence(
                    request.lab_id, request.question, limit=5
                )
            except LabNotFoundError:
                return self._blocked(
                    started,
                    request,
                    query_fingerprint,
                    "The selected lab does not exist or is not enabled.",
                    "Choose a reviewed lab from the lab catalog before using educational lab mode.",
                    workspace_id=workspace_id,
                )

        decision = assess_query(
            request.question,
            mode=request.mode,
            scope_acknowledged=request.scope_acknowledged,
            lab_id=request.lab_id,
        )
        if not decision.allowed:
            return self._blocked(
                started,
                request,
                query_fingerprint,
                decision.reason or "Request blocked by policy",
                decision.safe_response or "This request is outside the selected mode's scope.",
                workspace_id=workspace_id,
            )

        top_k = min(request.top_k or self.settings.default_top_k, self.settings.max_top_k)
        document_results, retrieval_mode = await self.retriever.search(
            request.question, top_k, request.document_ids, workspace_id=workspace_id
        )
        document_sources = [
            {
                "id": item.id,
                "document_id": item.document_id,
                "filename": item.filename,
                "page": item.page,
                "section": item.section,
                "content": item.content,
                "score": item.score,
            }
            for item in document_results
        ]
        sources = [*lab_sources, *document_sources]
        if lab_sources:
            retrieval_mode = (
                f"reviewed-lab+{retrieval_mode}" if document_sources else "reviewed-lab-manifest"
            )

        if not sources:
            answer = (
                "I don’t have indexed evidence to answer that question. Upload cybersecurity "
                "documents or select a reviewed demonstration lab and try again."
            )
            return ChatResponse(
                answer=answer,
                citations=[],
                safety="allowed",
                model="no-context",
                retrieval_mode=retrieval_mode,
                mode=request.mode,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )

        model_name = self.models.active_model
        try:
            answer = await self.models.answer(
                request.question,
                sources,
                mode=request.mode,
                lab_title=lab_title,
            )
        except LocalModelUnavailable:
            model_name = "retrieval-only-fallback"
            answer = self._retrieval_fallback(sources, request.mode, self.models.provider)

        citations = [
            Citation(
                source_id=f"S{index}",
                document_id=item["document_id"],
                chunk_id=item["id"],
                filename=item["filename"],
                page=item.get("page"),
                section=item.get("section"),
                score=round(float(item.get("score", 0.0)), 5),
                excerpt=self._excerpt(item["content"]),
            )
            for index, item in enumerate(sources, start=1)
        ]
        elapsed = int((time.perf_counter() - started) * 1000)
        self.db.audit(
            "query",
            "allowed",
            {
                "query_hash": query_fingerprint,
                "mode": request.mode,
                "lab_id": request.lab_id,
                "citations": [item.chunk_id for item in citations],
                "model": model_name,
                "retrieval": retrieval_mode,
            },
            workspace_id=workspace_id,
        )
        return ChatResponse(
            answer=answer,
            citations=citations,
            safety="allowed",
            model=model_name,
            retrieval_mode=retrieval_mode,
            mode=request.mode,
            latency_ms=elapsed,
        )

    def _blocked(
        self,
        started: float,
        request: QueryRequest,
        query_fingerprint: str,
        reason: str,
        response: str,
        *,
        workspace_id: str = "default",
    ) -> ChatResponse:
        self.db.audit(
            "query",
            "blocked",
            {
                "query_hash": query_fingerprint,
                "mode": request.mode,
                "lab_id": request.lab_id,
                "reason": reason,
            },
            workspace_id=workspace_id,
        )
        return ChatResponse(
            answer=response,
            citations=[],
            safety="blocked",
            safety_reason=reason,
            model="scope-policy",
            retrieval_mode="not-run",
            mode=request.mode,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )

    @staticmethod
    def _excerpt(text: str, limit: int = 380) -> str:
        compact = " ".join(text.split())
        return compact if len(compact) <= limit else compact[: limit - 1].rstrip() + "…"

    async def ingest_sample(self, *, workspace_id: str = "default") -> IngestItem:
        sample_md = """# Sentinel Sample Advisory: Cloud Identity Password Spray & Token Abuse

## Incident Summary
Between 02:14 UTC and 02:48 UTC, perimeter authentication telemetry recorded distributed low-and-slow authentication failures across 42 employee accounts from 6 cloud-hosted egress IPs. Each source IP attempted at most 2 passwords per username within a 15-minute window to stay below per-account lockout thresholds. Two accounts without phishing-resistant MFA experienced successful sign-ins followed by OAuth mail-read permission grants.

## Observed Behaviors & MITRE ATT&CK Mapping
- **T1110.003 (Brute Force: Password Spraying)**: Single source IPs authenticating against many distinct user accounts using common seasonal passwords.
- **T1078.004 (Valid Accounts: Cloud Accounts)**: Successful authentication using compromised credentials on legacy-enabled accounts.
- **T1528 (Steal Application Access Token)**: Post-authentication consent to an unverified OAuth application requesting `Mail.Read` and `offline_access` scopes.

## Telemetry & Detection Engineering
1. **Identity Fan-out Rule**: Alert when a single source IP or ASN fails authentication for 5 or more distinct `user_id` values within 10 minutes (`event.outcome == "failure"` and `distinct_count(user.name) >= 5`).
2. **Impossible / Anomalous Token Consent**: Alert on non-admin OAuth consent grants requesting high-privilege Graph/API scopes outside approved enterprise apps.
3. **Key Fields Required**: `timestamp`, `source.ip`, `user.name`, `auth.protocol`, `mfa.method`, `event.outcome`, `oauth.app_id`.
4. **Tuning & False Positives**: Exclude known corporate NAT gateways, vulnerability scanners, and automated service-principal health checks by `app_id` + static egress CIDR.

## Incident Response & Hardening Plan
- **Immediate Containment**: Revoke active refresh tokens and sessions for impacted accounts; disable the unverified OAuth app enterprise-wide; rotate compromised passwords.
- **Preventive Hardening**: Enforce FIDO2/WebAuthn phishing-resistant MFA, block legacy authentication protocols (IMAP/POP/SMTP AUTH), require admin approval for all third-party OAuth consent, and apply IP-based + identity-fan-out rate limiting.
"""
        return await self.ingest(
            "sample-identity-advisory.md",
            sample_md.encode("utf-8"),
            workspace_id=workspace_id,
        )

    @staticmethod
    def _retrieval_fallback(
        sources: list[dict], mode: str, provider: str = "ollama"
    ) -> str:
        if mode == "education_lab":
            opening = (
                "AI synthesis is currently unavailable, so I’m showing the reviewed lab instructions "
                "directly from the manifest."
            )
        else:
            opening = (
                "AI synthesis is currently unavailable, so I’m showing the most relevant evidence "
                "passages directly."
            )
        lines = [opening, "Most relevant evidence:"]
        for index, item in enumerate(sources[:5], start=1):
            excerpt = RAGService._excerpt(item["content"], 300)
            lines.append(f"• [S{index}] {excerpt}")
        if provider == "none":
            lines.append(
                "Configure a Cloud LLM API key (RAG_GEMINI_API_KEY or RAG_OPENAI_API_KEY) "
                "or local Ollama for synthesized cited answers."
            )
        else:
            lines.append(
                "Check your configured LLM provider (Ollama or Cloud API key) for synthesized cited answers."
            )
        return "\n\n".join(lines)
