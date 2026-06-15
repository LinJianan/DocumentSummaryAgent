from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
import json
import shutil
from typing import TypedDict, cast

from src.models import ImageResource, PageContent, ParsedDocument
from src.pdf_parser import parse_pdf, sha256_file


class IngestResult(TypedDict):
    document: ParsedDocument
    already_exists: bool


class DocumentLibrary:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def ingest_pdf(self, pdf_path: Path) -> IngestResult:
        document_id = sha256_file(pdf_path)
        document_dir = self.root / document_id
        metadata_path = document_dir / "metadata.json"
        if metadata_path.exists():
            return {"document": self.load(document_id), "already_exists": True}

        document = parse_pdf(pdf_path, document_dir)
        shutil.copy2(pdf_path, document_dir / pdf_path.name)
        self._write_document(document)
        return {"document": document, "already_exists": False}

    def load(self, document_id: str) -> ParsedDocument:
        document_dir = self.root / document_id
        metadata_path = document_dir / "metadata.json"
        pages_path = document_dir / "pages.json"
        resources_path = document_dir / "resources.json"

        metadata = _read_json_object(metadata_path)
        pages = _read_json_list(pages_path)
        images = _read_json_list(resources_path)

        return ParsedDocument(
            document_id=_expect_str(metadata, "document_id"),
            title=_expect_str(metadata, "title"),
            source_name=_expect_str(metadata, "source_name"),
            source_sha256=_expect_str(metadata, "source_sha256"),
            page_count=_expect_int(metadata, "page_count"),
            pages=tuple(
                PageContent(
                    page_number=_expect_int(cast(dict[str, object], page), "page_number"),
                    text=_expect_str(cast(dict[str, object], page), "text"),
                )
                for page in pages
                if isinstance(page, dict)
            ),
            images=tuple(
                ImageResource(
                    page_number=_expect_int(cast(dict[str, object], image), "page_number"),
                    filename=_expect_str(cast(dict[str, object], image), "filename"),
                    width=_expect_optional_int(cast(dict[str, object], image), "width"),
                    height=_expect_optional_int(cast(dict[str, object], image), "height"),
                )
                for image in images
                if isinstance(image, dict)
            ),
            document_dir=document_dir,
        )

    def list_documents(self) -> list[ParsedDocument]:
        documents: list[ParsedDocument] = []
        for child in sorted(self.root.iterdir()):
            if child.is_dir() and (child / "metadata.json").exists():
                documents.append(self.load(child.name))
        return documents

    def _write_document(self, document: ParsedDocument) -> None:
        metadata = {
            "document_id": document.document_id,
            "title": document.title,
            "source_name": document.source_name,
            "source_sha256": document.source_sha256,
            "page_count": document.page_count,
        }
        _write_json(document.document_dir / "metadata.json", metadata)
        _write_json(document.document_dir / "pages.json", [asdict(page) for page in document.pages])
        _write_json(
            document.document_dir / "resources.json",
            [asdict(image) for image in document.images],
        )
        (document.document_dir / "full_text.txt").write_text(document.full_text, encoding="utf-8")


def _write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def _read_json_object(path: Path) -> dict[str, object]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return cast(dict[str, object], value)


def _read_json_list(path: Path) -> list[object]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, list):
        raise ValueError(f"Expected JSON list in {path}")
    return cast(list[object], value)


def _expect_str(data: dict[str, object], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str):
        raise ValueError(f"Expected string key {key}")
    return value


def _expect_int(data: dict[str, object], key: str) -> int:
    value = data.get(key)
    if not isinstance(value, int):
        raise ValueError(f"Expected integer key {key}")
    return value


def _expect_optional_int(data: dict[str, object], key: str) -> int | None:
    value = data.get(key)
    if value is None or isinstance(value, int):
        return value
    raise ValueError(f"Expected optional integer key {key}")
