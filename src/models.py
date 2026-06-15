from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PageContent:
    page_number: int
    text: str


@dataclass(frozen=True)
class ImageResource:
    page_number: int
    filename: str
    width: int | None
    height: int | None


@dataclass(frozen=True)
class ParsedDocument:
    document_id: str
    title: str
    source_name: str
    source_sha256: str
    page_count: int
    pages: tuple[PageContent, ...]
    images: tuple[ImageResource, ...]
    document_dir: Path

    @property
    def full_text(self) -> str:
        return "\n\n".join(
            f"[Page {page.page_number}]\n{page.text}" for page in self.pages if page.text
        )
