import io

from fastapi import HTTPException, status

SUPPORTED_TYPES = {
    "text/plain",
    "text/markdown",
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.ms-excel",
}


def is_supported(mime_type: str) -> bool:
    return mime_type in SUPPORTED_TYPES


def supported_types_message() -> str:
    return "Supported file types: PDF, DOCX, XLSX, XLS, TXT, MD"


async def extract_text(content: bytes, mime_type: str) -> str:
    if not is_supported(mime_type):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f'File type "{mime_type}" is not supported. {supported_types_message()}',
        )

    match mime_type:
        case "text/plain" | "text/markdown":
            return content.decode("utf-8", errors="replace")

        case "application/pdf":
            return _extract_pdf(content)

        case "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
            return _extract_docx(content)

        case (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            | "application/vnd.ms-excel"
        ):
            return _extract_excel(content)

        case _:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f'Cannot extract text from "{mime_type}"',
            )


def _extract_pdf(content: bytes) -> str:
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(content))
        return "\n\n".join(
            page.extract_text() or "" for page in reader.pages
        ).strip()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to parse PDF: {exc}",
        ) from exc


def _extract_docx(content: bytes) -> str:
    try:
        from docx import Document

        doc = Document(io.BytesIO(content))
        return "\n\n".join(p.text for p in doc.paragraphs if p.text.strip())
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to parse DOCX: {exc}",
        ) from exc


def _extract_excel(content: bytes) -> str:
    try:
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
        lines: list[str] = []
        for ws in wb.worksheets:
            lines.append(f"[Sheet: {ws.title}]")
            for row in ws.iter_rows(values_only=True):
                cells = "\t".join("" if v is None else str(v) for v in row)
                if cells.strip():
                    lines.append(cells)
            lines.append("")
        return "\n".join(lines)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to parse Excel: {exc}",
        ) from exc
