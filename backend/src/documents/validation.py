"""
Documents domain — validation of untrusted uploaded files.

The browser-supplied content type and filename are only claims. The type is decided by the bytes.
"""

import csv
import io
import itertools
import zipfile
from typing import Any

from fastapi import HTTPException, UploadFile, status

PDF = "application/pdf"
PNG = "image/png"
JPEG = "image/jpeg"
CSV = "text/csv"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
XLS = "application/vnd.ms-excel"

SIGNATURES = {
    PDF: b"%PDF-",
    PNG: b"\x89PNG\r\n\x1a\n",
    JPEG: b"\xff\xd8\xff",
    XLS: b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",
}

READ_CHUNK_BYTES = 1024 * 1024


async def read_limited(file: UploadFile, max_bytes: int) -> bytes:
    """Read an upload, giving up as soon as it exceeds `max_bytes`."""
    chunks: list[bytes] = []
    size = 0
    while chunk := await file.read(READ_CHUNK_BYTES):
        size += len(chunk)
        if size > max_bytes:
            raise HTTPException(
                status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                f"File exceeds maximum size of {max_bytes // (1024 * 1024)}MB",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _is_text(content: bytes) -> bool:
    try:
        return "\x00" not in content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False


def _is_xlsx(content: bytes, max_unpacked_bytes: int) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            entries = archive.infolist()
    except zipfile.BadZipFile:
        return False
    # zipfile never yields more than the declared size, so declared sizes are a safe bound
    if sum(entry.file_size for entry in entries) > max_unpacked_bytes:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Spreadsheet is too large when unpacked")
    return {"[Content_Types].xml", "xl/workbook.xml"} <= {entry.filename for entry in entries}


def verify_file_type(content: bytes, declared: str | None, filename: str | None, max_unpacked_bytes: int) -> str:
    """Return the file's real MIME type, or raise 415 if it is not what it claims to be."""
    if declared == XLS and (filename or "").lower().endswith(".csv"):
        declared = CSV  # Windows browsers report .csv files as Excel when Excel is installed

    if declared == CSV:
        matches = _is_text(content)
    elif declared == XLSX:
        matches = _is_xlsx(content, max_unpacked_bytes)
    else:
        matches = declared in SIGNATURES and content.startswith(SIGNATURES[declared])

    if declared is None or not matches:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            "The file's contents do not match its type. Text files must be UTF-8.",
        )
    return declared


def parse_rows(content: bytes, mime_type: str, max_rows: int) -> list[dict[str, Any]]:
    """Parse a verified CSV or XLSX file into rows, or raise 413 past `max_rows`."""
    rows: list[dict[str, Any]]
    if mime_type == CSV:
        reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
        rows = list(itertools.islice(reader, max_rows + 1))
    else:
        import openpyxl

        # read_only streams the sheet instead of building every cell in memory
        workbook = openpyxl.load_workbook(io.BytesIO(content), read_only=True)
        try:
            sheet_rows = workbook.worksheets[0].iter_rows(values_only=True)
            headers = [str(h) if h is not None else "" for h in next(sheet_rows, ())]
            filled = (row for row in sheet_rows if any(cell is not None for cell in row))
            rows = [dict(zip(headers, row, strict=False)) for row in itertools.islice(filled, max_rows + 1)]
        finally:
            workbook.close()

    if len(rows) > max_rows:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"Import is limited to {max_rows} rows per file"
        )
    return rows
