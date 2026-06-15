from __future__ import annotations

from pathlib import Path
import hashlib
import mimetypes

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from src.models import ImageResource, PageContent, ParsedDocument


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_pdf(path: Path, document_dir: Path) -> ParsedDocument:
    document_id = sha256_file(path)
    document_dir.mkdir(parents=True, exist_ok=True)
    image_dir = document_dir / "resources"
    image_dir.mkdir(parents=True, exist_ok=True)

    try:
        reader = PdfReader(str(path))
    except PdfReadError as error:
        raise ValueError(f"Cannot read PDF: {path}") from error

    pages: list[PageContent] = []
    images: list[ImageResource] = []
    for index, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        pages.append(PageContent(page_number=index, text=text.strip()))
        images.extend(_extract_page_images(page, index, image_dir))

    title = _read_title(reader, path)
    return ParsedDocument(
        document_id=document_id,
        title=title,
        source_name=path.name,
        source_sha256=document_id,
        page_count=len(reader.pages),
        pages=tuple(pages),
        images=tuple(images),
        document_dir=document_dir,
    )


def _read_title(reader: PdfReader, path: Path) -> str:
    metadata = reader.metadata
    if metadata is not None and metadata.title:
        return str(metadata.title)
    return path.stem


def _extract_page_images(page: object, page_number: int, image_dir: Path) -> list[ImageResource]:
    extracted: list[ImageResource] = []
    images = getattr(page, "images", ())
    for image_index, image in enumerate(images, start=1):
        data = getattr(image, "data", None)
        if not isinstance(data, bytes):
            continue

        name = str(getattr(image, "name", f"image-{image_index}"))
        suffix = Path(name).suffix or _guess_suffix(data)
        filename = f"page-{page_number:04d}-image-{image_index:03d}{suffix}"
        (image_dir / filename).write_bytes(data)
        extracted.append(
            ImageResource(
                page_number=page_number,
                filename=f"resources/{filename}",
                width=_read_optional_int(image, "width"),
                height=_read_optional_int(image, "height"),
            )
        )
    return extracted


def _guess_suffix(data: bytes) -> str:
    mime_type = mimetypes.guess_type("x.bin")[0]
    if data.startswith(b"\x89PNG"):
        mime_type = "image/png"
    elif data.startswith(b"\xff\xd8"):
        mime_type = "image/jpeg"
    suffix = mimetypes.guess_extension(mime_type or "") if mime_type else None
    return suffix or ".bin"


def _read_optional_int(source: object, attribute: str) -> int | None:
    value = getattr(source, attribute, None)
    return value if isinstance(value, int) else None
