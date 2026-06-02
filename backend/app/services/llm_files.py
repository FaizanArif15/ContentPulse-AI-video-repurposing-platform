from __future__ import annotations

import base64
import hashlib
import re
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from textwrap import wrap
from typing import Any


OPENAI_INPUT_FILE_MIME_TYPES = {
    ".c": "text/x-c",
    ".cpp": "text/x-c++",
    ".cs": "text/x-csharp",
    ".css": "text/css",
    ".csv": "text/csv",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".go": "text/x-go",
    ".html": "text/html",
    ".java": "text/x-java",
    ".js": "text/javascript",
    ".json": "application/json",
    ".md": "text/markdown",
    ".odt": "application/vnd.oasis.opendocument.text",
    ".pdf": "application/pdf",
    ".php": "text/x-php",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".py": "text/x-python",
    ".rb": "text/x-ruby",
    ".rtf": "application/rtf",
    ".sh": "application/x-sh",
    ".tex": "text/x-tex",
    ".ts": "text/typescript",
    ".txt": "text/plain",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xml": "application/xml",
}

OPENAI_INPUT_FILE_EXTENSIONS = tuple(sorted(OPENAI_INPUT_FILE_MIME_TYPES))
AZURE_RESPONSES_INPUT_FILE_MIME_TYPES = {".pdf": "application/pdf"}


@dataclass(frozen=True)
class LLMFileInput:
    filename: str
    content_type: str
    data: bytes
    description: str

    @property
    def byte_length(self) -> int:
        return len(self.data)


def is_openai_input_file_supported(filename: str | None) -> bool:
    return Path(filename or "").suffix.lower() in OPENAI_INPUT_FILE_MIME_TYPES


def openai_input_file_mime_type(filename: str, content_type: str | None = None) -> str | None:
    _ = content_type
    return OPENAI_INPUT_FILE_MIME_TYPES.get(Path(filename).suffix.lower())


def supported_openai_input_file_extensions_text() -> str:
    return ", ".join(OPENAI_INPUT_FILE_EXTENSIONS)


def openai_file_input_from_path(
    path: Path,
    *,
    filename: str | None = None,
    content_type: str | None = None,
    description: str,
) -> LLMFileInput | None:
    display_name = safe_file_input_filename(filename or path.name)
    resolved_content_type = openai_input_file_mime_type(display_name, content_type)
    if resolved_content_type is None or not path.exists() or not path.is_file():
        return None
    return LLMFileInput(
        filename=display_name,
        content_type=resolved_content_type,
        data=path.read_bytes(),
        description=description,
    )


def openai_text_file_input(
    *,
    filename: str,
    text: str,
    content_type: str = "text/plain",
    description: str,
) -> LLMFileInput:
    return LLMFileInput(
        filename=safe_file_input_filename(filename),
        content_type=content_type,
        data=text.encode("utf-8"),
        description=description,
    )


def openai_document_file_input(
    document: Any,
    *,
    description: str | None = None,
) -> LLMFileInput | None:
    path_value = str(getattr(document, "path", "") or "")
    filename = str(getattr(document, "filename", "") or Path(path_value).name or "document.txt")
    asset_type = str(getattr(document, "asset_type", "") or "document")
    resolved_description = description or (
        f"Supporting document ({asset_type}) with guest, interviewer, questions, scripts, "
        "plans, or brand context."
    )

    if path_value:
        file_input = openai_file_input_from_path(
            Path(path_value),
            filename=filename,
            content_type=getattr(document, "content_type", None),
            description=resolved_description,
        )
        if file_input is not None:
            return file_input

    text = str(getattr(document, "extracted_text", "") or "").strip()
    if not text:
        return None

    fallback_name = safe_file_input_filename(f"{Path(filename).stem or 'document'}.txt")
    return openai_text_file_input(
        filename=fallback_name,
        text=text,
        description=resolved_description,
    )


def azure_text_file_input(
    *,
    filename: str,
    text: str,
    description: str,
) -> LLMFileInput:
    pdf_filename = safe_file_input_filename(f"{Path(filename).stem or 'document'}.pdf")
    return LLMFileInput(
        filename=pdf_filename,
        content_type="application/pdf",
        data=text_to_pdf_bytes(pdf_filename, text),
        description=description,
    )


def azure_document_file_input(
    document: Any,
    *,
    description: str | None = None,
) -> LLMFileInput | None:
    path_value = str(getattr(document, "path", "") or "")
    filename = str(getattr(document, "filename", "") or Path(path_value).name or "document.txt")
    asset_type = str(getattr(document, "asset_type", "") or "document")
    resolved_description = description or (
        f"Supporting document ({asset_type}) with guest, interviewer, questions, scripts, "
        "plans, or brand context."
    )

    if path_value:
        path = Path(path_value)
        display_name = safe_file_input_filename(filename)
        if path.suffix.lower() in AZURE_RESPONSES_INPUT_FILE_MIME_TYPES and path.exists() and path.is_file():
            return LLMFileInput(
                filename=display_name,
                content_type=AZURE_RESPONSES_INPUT_FILE_MIME_TYPES[path.suffix.lower()],
                data=path.read_bytes(),
                description=resolved_description,
            )

    text = str(getattr(document, "extracted_text", "") or "").strip()
    if not text:
        return None
    return azure_text_file_input(
        filename=filename,
        text=text,
        description=resolved_description,
    )


def azure_responses_file_inputs(file_inputs: list[LLMFileInput]) -> list[LLMFileInput]:
    converted: list[LLMFileInput] = []
    for file_input in file_inputs:
        if Path(file_input.filename).suffix.lower() == ".pdf" and file_input.content_type == "application/pdf":
            converted.append(file_input)
            continue
        text = file_input.data.decode("utf-8", errors="ignore").strip()
        if not text:
            text = file_input.description
        converted.append(
            azure_text_file_input(
                filename=file_input.filename,
                text=text,
                description=file_input.description,
            )
        )
    return converted


def openai_responses_file_part(file_input: LLMFileInput) -> dict[str, str]:
    encoded = base64.b64encode(file_input.data).decode("ascii")
    return {
        "type": "input_file",
        "filename": file_input.filename,
        "file_data": f"data:{file_input.content_type};base64,{encoded}",
    }


def llm_file_input_summary(file_input: LLMFileInput) -> dict[str, Any]:
    return {
        "filename": file_input.filename,
        "content_type": file_input.content_type,
        "description": file_input.description,
        "byte_length": file_input.byte_length,
        "sha256": hashlib.sha256(file_input.data).hexdigest(),
    }


def llm_file_manifest(file_inputs: list[LLMFileInput]) -> list[dict[str, Any]]:
    return [llm_file_input_summary(file_input) for file_input in file_inputs]


def safe_file_input_filename(filename: str) -> str:
    name = Path(filename or "document.txt").name
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "_", name).strip()
    return cleaned or "document.txt"


def text_to_pdf_bytes(title: str, text: str) -> bytes:
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.units import inch
    from reportlab.pdfgen import canvas

    buffer = BytesIO()
    page_width, page_height = letter
    margin = 0.55 * inch
    line_height = 10
    max_chars = 112
    pdf = canvas.Canvas(buffer, pagesize=letter)

    def start_page() -> float:
        pdf.setFont("Helvetica-Bold", 10)
        pdf.drawString(margin, page_height - margin, _pdf_safe_text(title))
        pdf.setFont("Courier", 8)
        return page_height - margin - 16

    y = start_page()
    for raw_line in text.splitlines() or [""]:
        line = raw_line.expandtabs(2)
        chunks = wrap(
            line,
            width=max_chars,
            replace_whitespace=False,
            drop_whitespace=False,
            break_long_words=True,
        ) or [""]
        for chunk in chunks:
            if y < margin:
                pdf.showPage()
                y = start_page()
            pdf.drawString(margin, y, _pdf_safe_text(chunk))
            y -= line_height

    pdf.save()
    return buffer.getvalue()


def _pdf_safe_text(text: str) -> str:
    return text.encode("latin-1", errors="replace").decode("latin-1")
