# Sentinel RAG architecture

## Design choice: secure modular monolith

Sentinel is intentionally a modular monolith for the local/small-team stage. FastAPI serves one same-origin web application and composes independent ingestion, retrieval, generation, policy, lab-catalog, and persistence modules. This is easier to operate and audit than premature microservices while preserving boundaries that can later be extracted.

```text
Browser SPA
   │ same-origin JSON / multipart
FastAPI API routes
   │
Application container
   ├── RAG service ── policy gate
   │      ├── parser/chunker ── SQLite documents/chunks
   │      ├── hybrid retriever ── TF-IDF + local Ollama vectors
   │      └── local generator ── grounded Ollama prompt
   └── reviewed lab catalog ── versioned JSON manifests + local assets
```

## Runtime boundaries

- **Control plane:** FastAPI, policy decisions, lab catalog, audit metadata.
- **Knowledge plane:** uploaded text, chunks, local vectors, citation metadata.
- **Model plane:** local Ollama endpoint only. It receives the question and selected evidence.
- **Lab plane:** separately launched Docker Compose projects with private networks and fixed lab-only targets. The web application documents commands but does not execute shell commands.

Separating the lab plane is important: a prompt cannot cause the RAG server to execute tools, start containers, scan hosts, or change a lab target.

## Request flow

1. File extension and size are checked; names are normalized.
2. A parser extracts text without executing document content.
3. Page/section-aware chunks are stored transactionally in SQLite.
4. Local embeddings are generated if Ollama is available; otherwise lexical retrieval remains available.
5. Each question is classified by mode and scope.
6. The retriever selects document chunks. In lab mode, reviewed manifest steps become additional evidence.
7. The local model receives delimited untrusted evidence and a mode-specific policy prompt.
8. The response maps source IDs back to exact chunks or lab steps.

## Modes

### Defensive

Default. Supports explanation, threat modeling, ATT&CK mapping, detection engineering, hardening, and incident response. Requests for operational harmful capability are redirected.

### Authorized lab

Requires all of the following:

- a repository-owned, reviewed lab ID;
- explicit acknowledgement in the request;
- commands whose targets are fixed by that lab manifest;
- no request to adapt the workflow to a public, production, third-party, or otherwise external target.

This mode may explain each attack-simulation step and its commands, but it keeps the activity inside the lab and pairs it with observation, detection, remediation, validation, and cleanup.

## Scaling path

The current architecture is appropriate for a single user or small corpus. Upgrade components independently when measurements justify it:

| Concern | Current | Scale-up option |
|---|---|---|
| Metadata | SQLite | PostgreSQL |
| Sparse search | in-process TF-IDF | OpenSearch/BM25 |
| Vectors | SQLite float32 blobs | Qdrant or pgvector |
| Ingestion | request task | Redis queue + isolated workers |
| Models | one Ollama endpoint | dedicated local inference pool |
| Files | upload memory | encrypted object storage + AV/CDR pipeline |
| Identity | local-only | OIDC/SSO + RBAC/ABAC |
| Audit | SQLite metadata | append-only signed event store |

Do not move to microservices until corpus size, concurrent ingestion, model scheduling, or organizational ownership requires it.
