from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(slots=True)
class TextSegment:
    text: str
    page: int | None = None
    section: str | None = None


@dataclass(slots=True)
class Chunk:
    text: str
    ordinal: int
    page: int | None = None
    section: str | None = None


def normalize_text(text: str) -> str:
    text = text.replace("\x00", " ").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _boundary(text: str, start: int, target: int) -> int:
    """Find a readable boundary near target without making tiny chunks."""
    if target >= len(text):
        return len(text)
    floor = start + int((target - start) * 0.62)
    window = text[floor:target]
    for marker in ("\n\n", "\n", ". ", "; ", " "):
        pos = window.rfind(marker)
        if pos >= 0:
            return floor + pos + len(marker)
    return target


def chunk_segments(
    segments: list[TextSegment], chunk_size: int = 1400, overlap: int = 220
) -> list[Chunk]:
    if overlap >= chunk_size:
        raise ValueError("overlap must be smaller than chunk_size")

    chunks: list[Chunk] = []
    ordinal = 0
    for segment in segments:
        text = normalize_text(segment.text)
        if not text:
            continue
        start = 0
        while start < len(text):
            target = min(start + chunk_size, len(text))
            end = _boundary(text, start, target)
            if end <= start:
                end = target
            piece = text[start:end].strip()
            if piece:
                chunks.append(
                    Chunk(
                        text=piece,
                        ordinal=ordinal,
                        page=segment.page,
                        section=segment.section,
                    )
                )
                ordinal += 1
            if end >= len(text):
                break
            next_start = max(end - overlap, start + 1)
            while next_start < end and not text[next_start].isspace():
                next_start += 1
            start = next_start
    return chunks
