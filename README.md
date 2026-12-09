# Sentinel RAG

A fully local cybersecurity learning workspace for **citation-grounded defensive analysis** and **reviewed, isolated demonstration labs**.

Sentinel indexes reports, standards, advisories, playbooks, logs, and notes; retrieves exact supporting passages; and uses a local Ollama model to explain behavior, map ATT&CK techniques, design detections, recommend mitigations, and guide learners through bounded attack-and-defense scenarios.

## What is included

### Knowledge and analysis

- PDF, DOCX, HTML, Markdown, text, CSV, JSON, XML, YAML, logs, RST, and AsciiDoc ingestion
- Page/section-aware chunking and SHA-256 duplicate detection
- Hybrid Ollama-embedding + TF-IDF retrieval with automatic lexical fallback
- Local Ollama generation, inline source IDs, inspectable excerpts, and document filtering
- Prompt-injection boundary: uploaded documents are untrusted reference data

### Guided labs

- Version-controlled, reviewed lab manifests—not model-generated shell jobs
- Explicit scope acknowledgement and fixed lab-only targets
- Prerequisites, topology, objectives, ordered commands, explanations, observations, detections, defenses, validation, and cleanup
- Lab-aware chat that may explain reviewed commands but cannot substitute external targets
- Local progress tracking and copyable command blocks

The included runnable lab is:

**Password Spray: Simulate, Detect, Defend** — a private Docker Compose environment that generates synthetic authentication events, detects identity fan-out, enables rate limiting, validates the outcome, and deletes all artifacts.

### User experience

- Focused navigation for Ask, Knowledge, and Labs
- Responsive desktop/mobile layout
- Drag-and-drop ingestion and index status
- Source filtering, evidence drawer, formatted answers, and answer copying
- Guided lab stepper, progress, command copying, expected observations, and scope state
- Local model and retrieval health indicators

## Architecture

Sentinel uses a **secure modular monolith**: one easy-to-operate FastAPI process with explicit modules for API routing, policy, ingestion, retrieval, generation, persistence, and reviewed lab content.

```text
Browser workspace
       │
FastAPI routes + security headers
       │
Application container
  ├── RAG service ── scope/policy gate
  │    ├── parsers + chunker ── SQLite
  │    ├── hybrid retriever ── TF-IDF + Ollama vectors
  │    └── local grounded generator
  └── reviewed lab catalog ── JSON manifests + Docker assets
```

The RAG server never executes chat-generated commands. Demonstration environments are a separate lab plane launched manually from reviewed repository assets. See:

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
- [`docs/LAB-AUTHORING.md`](docs/LAB-AUTHORING.md)
- [`docs/SECURITY.md`](docs/SECURITY.md)

## Quick start

### 1. Install

```bash
cd cyber-rag
python -m venv .venv
source .venv/bin/activate                 # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

### 2. Install local models

Install Ollama, start it, then pull the configured models:

```bash
ollama pull qwen2.5:7b
ollama pull nomic-embed-text
```

You may set `RAG_CHAT_MODEL` in `.env` to another local Ollama model. If Ollama is unavailable, document retrieval, citations, lab instructions, and the UI remain available; generated synthesis falls back to showing the most relevant reviewed evidence.

### 3. Run Sentinel

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>. API documentation is at <http://127.0.0.1:8000/docs>.

> Keep the loopback binding unless you add authentication, TLS, rate limits, CSRF controls, and network access policy. This local MVP has no user authentication.

## Run the included lab

Use the **Guided labs** screen for the complete reviewed runbook. The lab requires Docker Engine and Docker Compose v2.

```bash
cd labs/password-spray-detection
docker compose config
docker compose build
docker compose up -d auth-api
docker compose run --rm simulator
docker compose run --rm detector
```

Enable the illustrative defensive control and repeat:

```bash
ENFORCE_RATE_LIMIT=true docker compose up -d --force-recreate auth-api
docker compose exec auth-api sh -c ': > /logs/auth.jsonl'
docker compose run --rm simulator
docker compose run --rm detector
```

Always clean up:

```bash
docker compose down --volumes --remove-orphans
```

The target has no published host port, the network is marked internal, and the simulator has a hardcoded hostname allowlist.

## Configuration

| Variable | Default | Purpose |
|---|---:|---|
| `RAG_OLLAMA_URL` | `http://127.0.0.1:11434` | Local Ollama endpoint |
| `RAG_CHAT_MODEL` | `qwen2.5:7b` | Local generation model |
| `RAG_EMBED_MODEL` | `nomic-embed-text` | Local embedding model |
| `RAG_EMBEDDING_PROVIDER` | `ollama` | `ollama` hybrid or `tfidf` lexical retrieval |
| `RAG_DATA_DIR` | `./data` | SQLite storage directory |
| `RAG_LABS_DIR` | `./labs` | Reviewed lab catalog |
| `RAG_ENABLE_LABS` | `true` | Enable the lab API and workspace |
| `RAG_CHUNK_SIZE` | `1400` | Maximum chunk characters |
| `RAG_CHUNK_OVERLAP` | `220` | Approximate overlap characters |
| `RAG_MAX_FILE_MB` | `20` | Per-file upload limit |
| `RAG_DEFAULT_TOP_K` | `5` | Retrieved document passages |

Changing the embedding model does not automatically re-embed existing chunks in this version. Re-upload documents or add a background re-index operation before changing models in a long-lived deployment.

## API examples

Upload evidence:

```bash
curl -F "files=@incident-report.pdf" -F "files=@hardening-guide.md" \
  http://127.0.0.1:8000/api/documents
```

Ask a defensive question:

```bash
curl -X POST http://127.0.0.1:8000/api/chat \
  -H 'Content-Type: application/json' \
  -d '{"question":"Design detections supported by these sources.","mode":"defensive"}'
```

Ask inside a reviewed lab:

```bash
curl -X POST http://127.0.0.1:8000/api/chat \
  -H 'Content-Type: application/json' \
  -d '{
    "question":"Explain the detector command and expected output.",
    "mode":"education_lab",
    "lab_id":"password-spray-detection",
    "scope_acknowledged":true
  }'
```

## Tests

```bash
pytest
node --check app/static/app.js
```

The suite covers parsing, chunking, retrieval, policy decisions, lab manifest loading, lab evidence, API behavior, and external-target rejection.

## Production path

For larger or multi-user deployments, add OIDC/RBAC, per-project isolation, encryption keys, parser sandboxing, malware scanning/content disarm, asynchronous ingestion workers, PostgreSQL, Qdrant or pgvector, BM25/reranking, signed lab reviews, and tamper-evident audit export. Move to separate services only when concurrency, corpus size, or organizational ownership requires it.
