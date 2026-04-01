"""
tests.test_docx_loader
======================

Tests for DOCX document ingestion using DocumentLoader.

Goals:
- Validate DOCX parsing
- Ensure text extraction works
- Ensure invalid files are handled safely
"""

import io
import pytest
from fastapi import UploadFile

from docx import Document

from convo_backend.discussion_guide.ingestion.document_loader import DocumentLoader


# ============================================================
# Helper: Create UploadFile
# ============================================================

def create_upload_file(filename: str, content: bytes) -> UploadFile:
    """
    Create a FastAPI UploadFile for testing.
    """

    file_obj = io.BytesIO(content)

    return UploadFile(
        filename=filename,
        file=file_obj
    )


# ============================================================
# Helper: Generate DOCX in Memory
# ============================================================

def generate_docx_bytes(text: str) -> bytes:
    """
    Generate a DOCX file in memory containing the provided text.
    """

    doc = Document()
    doc.add_paragraph(text)

    buffer = io.BytesIO()
    doc.save(buffer)

    buffer.seek(0)

    return buffer.read()


# ============================================================
# Test: DOCX Parsing
# ============================================================

@pytest.mark.asyncio
async def test_docx_loader_extracts_text():

    loader = DocumentLoader()

    docx_bytes = generate_docx_bytes(
        "Customer onboarding interview guide"
    )

    upload = create_upload_file("guide.docx", docx_bytes)

    text = await loader.load(upload)

    assert isinstance(text, str)
    assert "Customer onboarding" in text


# ============================================================
# Test: Multiple Paragraph Extraction
# ============================================================

@pytest.mark.asyncio
async def test_docx_loader_multiple_paragraphs():

    loader = DocumentLoader()

    doc = Document()
    doc.add_paragraph("Introduction")
    doc.add_paragraph("What is your first impression of the product?")
    doc.add_paragraph("Follow-up: Why?")

    buffer = io.BytesIO()
    doc.save(buffer)
    buffer.seek(0)

    upload = create_upload_file("research_guide.docx", buffer.read())

    text = await loader.load(upload)

    assert "Introduction" in text
    assert "first impression" in text
    assert "Follow-up" in text


# ============================================================
# Test: Empty DOCX Handling
# ============================================================

@pytest.mark.asyncio
async def test_docx_loader_handles_empty_docx():

    loader = DocumentLoader()

    doc = Document()

    buffer = io.BytesIO()
    doc.save(buffer)
    buffer.seek(0)

    upload = create_upload_file("empty.docx", buffer.read())

    text = await loader.load(upload)

    assert isinstance(text, str)


# ============================================================
# Test: Reject Non-DOCX File
# ============================================================

@pytest.mark.asyncio
async def test_docx_loader_rejects_invalid_extension():

    loader = DocumentLoader()

    upload = create_upload_file("file.pdf", b"not a docx")

    with pytest.raises(Exception):
        await loader.load(upload)