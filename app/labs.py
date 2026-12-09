from __future__ import annotations

import json
import re
from pathlib import Path

from .models import LabDetail, LabSummary


class LabNotFoundError(KeyError):
    pass


class LabCatalog:
    """Loads reviewed, repository-owned lab manifests.

    Lab IDs come from validated local manifests; users cannot provide arbitrary command
    blocks or target definitions through the API.
    """

    def __init__(self, root: Path, enabled: bool = True):
        self.root = root
        self.enabled = enabled

    def _load_all(self) -> list[LabDetail]:
        if not self.enabled or not self.root.exists():
            return []
        labs: list[LabDetail] = []
        for manifest in sorted(self.root.glob("*/lab.json")):
            try:
                payload = json.loads(manifest.read_text(encoding="utf-8"))
                payload["workspace_path"] = f"labs/{payload.get('id', manifest.parent.name)}"
                lab = LabDetail.model_validate(payload)
                if lab.status == "reviewed":
                    labs.append(lab)
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                # A malformed repository manifest is excluded rather than partially served.
                print(f"Skipping invalid lab manifest {manifest}: {exc}")
        return labs

    def list(self) -> list[LabSummary]:
        return [LabSummary.from_detail(lab) for lab in self._load_all()]

    def get(self, lab_id: str) -> LabDetail:
        for lab in self._load_all():
            if lab.id == lab_id:
                return lab
        raise LabNotFoundError(lab_id)

    def relevant_evidence(self, lab_id: str, query: str, limit: int = 4) -> list[dict]:
        lab = self.get(lab_id)
        query_terms = set(re.findall(r"[a-z0-9_-]{3,}", query.lower()))
        candidates: list[tuple[float, dict]] = []
        for index, step in enumerate(lab.steps):
            commands = "\n".join(
                f"Command ({command.shell}): {command.command}\nPurpose: {command.explanation}"
                for command in step.commands
            )
            expected = "\n".join(f"Expected: {item}" for item in step.expected)
            content = "\n".join(
                item
                for item in (
                    step.description,
                    commands,
                    expected,
                    f"Safety boundary: {step.safety_note}" if step.safety_note else "",
                )
                if item
            )
            terms = set(re.findall(r"[a-z0-9_-]{3,}", content.lower()))
            overlap = len(query_terms & terms) / max(len(query_terms), 1)
            # Preserve manifest order as a small tie-breaker.
            score = overlap + (0.001 * (len(lab.steps) - index))
            candidates.append(
                (
                    score,
                    {
                        "id": f"lab:{lab.id}:{step.id}",
                        "document_id": f"lab:{lab.id}",
                        "filename": f"Lab · {lab.title}",
                        "page": None,
                        "section": f"{step.phase.title()} · {step.title}",
                        "content": content,
                        "score": min(1.0, max(0.25, score)),
                    },
                )
            )
        candidates.sort(key=lambda item: item[0], reverse=True)
        return [item for _, item in candidates[:limit]]
