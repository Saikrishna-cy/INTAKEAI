"""
discussion_guide.ingestion.document_loader
===========================================

Extracts raw text from uploaded discussion guide documents.

Responsibilities:
- Detect document type
- Extract raw text
- Normalize line structure

Supported formats:
- PDF
- DOCX
- TXT

Design Principles:
- No database logic
- No FastAPI logic
- No parsing or structure detection
- Deterministic and testable

This module ONLY converts files → raw text.
"""

from __future__ import annotations

from typing import Optional
from io import BytesIO

from fastapi import UploadFile

from docx import Document
from pdfminer.high_level import extract_text


# ============================================================
# Document Loader
# ============================================================


class DocumentLoader:
    """
    Extracts raw text from uploaded files.

    The loader performs only one responsibility:
    converting binary document formats into plain text
    that can be processed by later stages.

    Pipeline position:

        UploadFile
            ↓
        DocumentLoader
            ↓
        raw_text
            ↓
        LayoutParser
    """

    # --------------------------------------------------------
    # Public API
    # --------------------------------------------------------

    async def load(self, file: UploadFile) -> str:
        """
        Load and extract raw text from an uploaded file.

        Supported formats:
            - PDF
            - DOCX
            - TXT

        Raises:
            ValueError if file format is unsupported.
        """

        filename = file.filename or ""
        extension = filename.lower().split(".")[-1]

        content = await file.read()

        if extension == "pdf":
            return self._load_pdf(content)

        if extension == "docx":
            return self._load_docx(content)

        if extension == "txt":
            return self._load_txt(content)

        raise ValueError(f"Unsupported file format: {extension}")

    # --------------------------------------------------------
    # PDF Loader
    # --------------------------------------------------------

    def _load_pdf(self, file_bytes: bytes) -> str:
        """
        Extract text from a PDF file.

        Uses pdfminer.six which performs layout-aware
        extraction and preserves reading order when possible.

        Reference:
        https://pdfminersix.readthedocs.io
        """

        with BytesIO(file_bytes) as buffer:
            text = extract_text(buffer)

        return self._normalize_output(text)

    # --------------------------------------------------------
    # DOCX Loader
    # --------------------------------------------------------

    def _load_docx(self, file_bytes: bytes) -> str:
        """
        Extract text from a Microsoft Word document.

        Uses python-docx which reads document paragraphs
        sequentially.

        Reference:
        https://python-docx.readthedocs.io
        """

        with BytesIO(file_bytes) as buffer:
            document = Document(buffer)

        paragraphs = []

        for paragraph in document.paragraphs:
            text = paragraph.text.strip()

            if text:
                paragraphs.append(text)

        return self._normalize_output("\n".join(paragraphs))

    # --------------------------------------------------------
    # TXT Loader
    # --------------------------------------------------------

    def _load_txt(self, file_bytes: bytes) -> str:
        """
        Extract text from a plain text file.

        Assumes UTF-8 encoding.
        """

        try:
            text = file_bytes.decode("utf-8")
        except UnicodeDecodeError:
            text = file_bytes.decode("latin-1")

        return self._normalize_output(text)

    # --------------------------------------------------------
    # Internal Helpers
    # --------------------------------------------------------

    def _normalize_output(self, text: Optional[str]) -> str:
        """
        Normalize raw text output.

        Goals:
        - unify newline formatting
        - remove excessive blank lines
        - trim surrounding whitespace
        """

        if not text:
            return ""

        lines = [line.rstrip() for line in text.splitlines()]

        cleaned_lines = []
        previous_blank = False

        for line in lines:

            if not line.strip():
                if not previous_blank:
                    cleaned_lines.append("")
                previous_blank = True
                continue

            cleaned_lines.append(line)
            previous_blank = False

        return "\n".join(cleaned_lines).strip()
