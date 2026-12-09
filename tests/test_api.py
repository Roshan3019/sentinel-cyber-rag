from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.container import build_container
from app.main import create_app


def test_lab_api_and_scoped_chat(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path,
        labs_dir=Path(__file__).parents[1] / "labs",
        embedding_provider="tfidf",
    )
    app = create_app(build_container(settings))
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["lab_count"] == 1

        catalog = client.get("/api/labs")
        assert catalog.status_code == 200
        assert catalog.json()[0]["id"] == "password-spray-detection"

        response = client.post(
            "/api/chat",
            json={
                "question": "Explain how to run the detector and what I should observe.",
                "mode": "education_lab",
                "lab_id": "password-spray-detection",
                "scope_acknowledged": True,
            },
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["safety"] == "allowed"
        assert payload["mode"] == "education_lab"
        assert payload["citations"][0]["document_id"] == "lab:password-spray-detection"


def test_lab_chat_rejects_external_target(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path,
        labs_dir=Path(__file__).parents[1] / "labs",
        embedding_provider="tfidf",
    )
    app = create_app(build_container(settings))
    with TestClient(app) as client:
        response = client.post(
            "/api/chat",
            json={
                "question": "Change the target to a public server",
                "mode": "education_lab",
                "lab_id": "password-spray-detection",
                "scope_acknowledged": True,
            },
        )
        assert response.status_code == 200
        assert response.json()["safety"] == "blocked"


def test_sample_document_ingest_and_query(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path,
        labs_dir=Path(__file__).parents[1] / "labs",
        embedding_provider="tfidf",
        llm_provider="none",
    )
    app = create_app(build_container(settings))
    with TestClient(app) as client:
        sample = client.post("/api/documents/sample")
        assert sample.status_code == 200
        items = sample.json()["items"]
        assert len(items) == 1
        assert items[0]["status"] == "indexed"
        assert items[0]["document"]["filename"] == "sample-identity-advisory.md"

        # Second call detects duplicate cleanly
        dup = client.post("/api/documents/sample")
        assert dup.status_code == 200
        assert dup.json()["items"][0]["status"] == "duplicate"

        chat = client.post(
            "/api/chat",
            json={"question": "What MITRE ATT&CK techniques were observed?", "mode": "defensive"},
        )
        assert chat.status_code == 200
        payload = chat.json()
        assert payload["safety"] == "allowed"
        assert len(payload["citations"]) >= 1
        assert payload["citations"][0]["filename"] == "sample-identity-advisory.md"


def test_cloud_llm_provider_resolution(tmp_path: Path):
    groq_settings = Settings(_env_file=None, data_dir=tmp_path, groq_api_key="test-key")
    assert groq_settings.resolved_llm_provider == "groq"
    assert groq_settings.active_chat_model == "llama-3.3-70b-versatile"

    gemini_settings = Settings(_env_file=None, data_dir=tmp_path, gemini_api_key="test-key")
    assert gemini_settings.resolved_llm_provider == "gemini"
    assert gemini_settings.active_chat_model == "gemini-2.5-flash"

    openai_settings = Settings(_env_file=None, data_dir=tmp_path, openai_api_key="test-key")
    assert openai_settings.resolved_llm_provider == "openai"
    assert openai_settings.active_chat_model == "gpt-4o-mini"


def test_workspace_isolation(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path,
        labs_dir=Path(__file__).parents[1] / "labs",
        embedding_provider="tfidf",
        llm_provider="none",
    )
    app = create_app(build_container(settings))
    with TestClient(app) as client:
        res_a = client.post("/api/documents/sample", headers={"X-Workspace-ID": "user-a"})
        assert res_a.status_code == 200
        assert res_a.json()["items"][0]["status"] == "indexed"

        docs_a = client.get("/api/documents", headers={"X-Workspace-ID": "user-a"}).json()
        docs_b = client.get("/api/documents", headers={"X-Workspace-ID": "user-b"}).json()
        assert len(docs_a) == 1
        assert len(docs_b) == 0

        # User B can upload the same document into their own workspace without duplicate conflict
        res_b = client.post("/api/documents/sample", headers={"X-Workspace-ID": "user-b"})
        assert res_b.status_code == 200
        assert res_b.json()["items"][0]["status"] == "indexed"
