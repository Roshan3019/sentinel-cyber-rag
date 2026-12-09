from pathlib import Path

from app.labs import LabCatalog


LABS = Path(__file__).parents[1] / "labs"


def test_catalog_loads_reviewed_password_spray_lab():
    catalog = LabCatalog(LABS)
    labs = catalog.list()
    assert any(lab.id == "password-spray-detection" for lab in labs)
    lab = catalog.get("password-spray-detection")
    assert lab.scope.allowed_targets == ["auth-api:8080"]
    assert any(step.phase == "cleanup" for step in lab.steps)


def test_lab_evidence_contains_reviewed_commands():
    catalog = LabCatalog(LABS)
    evidence = catalog.relevant_evidence(
        "password-spray-detection", "How do I run the detector?", limit=3
    )
    assert evidence
    assert any("docker compose run --rm detector" in item["content"] for item in evidence)
    assert all(item["document_id"] == "lab:password-spray-detection" for item in evidence)
