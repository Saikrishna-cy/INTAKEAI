"""
document_cleaner.py

Purpose
-------
Normalize and clean structured discussion guide text.

Raw documents extracted from PDFs or DOCX often contain:
- page numbers
- repeated headers/footers
- broken whitespace
- duplicated lines
- formatting artifacts

This module performs deterministic cleanup operations to improve
downstream AI extraction accuracy.

Input
-----
StructuredDocument (output from LayoutParser)

Output
------
CleanDocument

Design Principles
-----------------
- deterministic transformations
- idempotent cleaning steps
- minimal assumptions
- preserve semantic structure
"""

from __future__ import annotations

import re
from typing import List
from dataclasses import dataclass


# -------------------------------------------------------------------------
# Data Structures
# -------------------------------------------------------------------------

@dataclass
class CleanDocument:
    """
    Final cleaned representation used by the AI extraction pipeline.

    Attributes
    ----------
    sections : list
        Structured sections
    paragraphs : list[str]
        Clean paragraphs
    bullets : list[str]
        Clean bullet items
    metadata : dict
        Metadata propagated from upstream pipeline
    """

    sections: list
    paragraphs: List[str]
    bullets: List[str]
    metadata: dict


# -------------------------------------------------------------------------
# Cleaner
# -------------------------------------------------------------------------

class DocumentCleaner:
    """
    Normalize messy structured document content.

    Typical cleanup tasks:
    - remove page numbers
    - remove repeating headers
    - normalize whitespace
    - remove duplicate lines
    """

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def clean(self, structured_doc) -> CleanDocument:
        """
        Execute full cleaning pipeline.

        Parameters
        ----------
        structured_doc : StructuredDocument

        Returns
        -------
        CleanDocument
        """

        paragraphs = structured_doc.paragraphs
        bullets = structured_doc.bullets

        paragraphs = self.remove_headers(paragraphs)
        paragraphs = self.remove_page_numbers(paragraphs)
        paragraphs = self.normalize_whitespace(paragraphs)
        paragraphs = self.remove_duplicate_lines(paragraphs)

        bullets = self.normalize_whitespace(bullets)
        bullets = self.remove_duplicate_lines(bullets)

        return CleanDocument(
            sections=structured_doc.sections,
            paragraphs=paragraphs,
            bullets=bullets,
            metadata=structured_doc.metadata,
        )

    # ------------------------------------------------------------------
    # Cleaning Steps
    # ------------------------------------------------------------------

    def remove_headers(self, lines: List[str]) -> List[str]:
        """
        Remove likely header/footer lines.

        Heuristics:
        - very short lines repeated many times
        - document title appearing on each page
        """

        line_counts = {}
        for line in lines:
            line_counts[line] = line_counts.get(line, 0) + 1

        cleaned = []

        for line in lines:

            # repeated short line → likely header/footer
            if len(line) < 60 and line_counts.get(line, 0) > 3:
                continue

            cleaned.append(line)

        return cleaned

    # ------------------------------------------------------------------

    def remove_page_numbers(self, lines: List[str]) -> List[str]:
        """
        Remove common page number patterns.

        Examples removed:
        - "Page 1"
        - "Page 2 of 10"
        - "1"
        """

        cleaned = []

        for line in lines:

            if re.match(r"^page\s*\d+", line.lower()):
                continue

            if re.match(r"^\d+$", line.strip()):
                continue

            cleaned.append(line)

        return cleaned

    # ------------------------------------------------------------------

    def normalize_whitespace(self, lines: List[str]) -> List[str]:
        """
        Normalize whitespace artifacts.

        Fixes:
        - multiple spaces
        - stray newlines
        - trailing whitespace
        """

        normalized = []

        for line in lines:

            line = re.sub(r"\s+", " ", line)
            line = line.strip()

            if line:
                normalized.append(line)

        return normalized

    # ------------------------------------------------------------------

    def remove_duplicate_lines(self, lines: List[str]) -> List[str]:
        """
        Remove duplicate consecutive lines.

        Common with PDF extraction artifacts.
        """

        seen = set()
        cleaned = []

        for line in lines:

            if line in seen:
                continue

            seen.add(line)
            cleaned.append(line)

        return cleaned