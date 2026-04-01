"""
discussion_guide.ingestion.layout_parser
========================================

Recovers structural signals from raw document text.

Responsibilities:
- Detect document sections
- Detect bullet lists
- Detect question blocks
- Detect time markers
- Produce a structured representation

Pipeline position:

    DocumentLoader
          ↓
      raw_text
          ↓
      LayoutParser
          ↓
   StructuredDocument
          ↓
    DocumentCleaner

Design Principles:
- No database logic
- No FastAPI dependencies
- No AI usage
- Deterministic parsing rules
- Fully unit testable
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional
import re


# ============================================================
# Structured Document Models
# ============================================================


@dataclass
class StructuredParagraph:
    """
    Represents a single paragraph of text.

    Metadata flags allow later pipeline stages to
    identify structural meaning.
    """

    text: str
    is_bullet: bool = False
    is_question: bool = False
    time_marker: Optional[str] = None


@dataclass
class StructuredSection:
    """
    Represents a detected section in the document.

    Example:

        Introduction
            paragraph
            paragraph
            bullet
    """

    title: str
    paragraphs: List[StructuredParagraph] = field(default_factory=list)


@dataclass
class StructuredDocument:
    """
    Parsed representation of a document.

    This is NOT the domain model yet.
    It is an intermediate structure used by the
    ingestion pipeline.
    """

    sections: List[StructuredSection] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)


# ============================================================
# Layout Parser
# ============================================================


class LayoutParser:
    """
    Recovers structural layout from raw document text.

    The parser uses heuristic rules to detect:

        - Sections
        - Bullet lists
        - Question sentences
        - Time markers

    The result is a StructuredDocument which can
    later be normalized and converted into a
    DiscussionGuide domain model.
    """

    # --------------------------------------------------------
    # Public API
    # --------------------------------------------------------

    def parse(self, raw_text: str) -> StructuredDocument:
        """
        Parse raw text into a structured document.
        """

        lines = [line.strip() for line in raw_text.split("\n")]

        sections = self.detect_sections(lines)

        return StructuredDocument(
            sections=sections,
            metadata={
                "line_count": len(lines)
            }
        )

    # --------------------------------------------------------
    # Section Detection
    # --------------------------------------------------------

    def detect_sections(self, lines: List[str]) -> List[StructuredSection]:
        """
        Detect sections using heuristic signals.

        Typical section patterns include:

            "Section 1"
            "Introduction"
            "Goals"
            "Context"
        """

        sections: List[StructuredSection] = []

        current_section = StructuredSection(title="Document")

        for line in lines:

            if not line:
                continue

            if self._is_section_header(line):

                # Start new section
                sections.append(current_section)

                current_section = StructuredSection(
                    title=line
                )

                continue

            paragraph = self._parse_paragraph(line)

            current_section.paragraphs.append(paragraph)

        sections.append(current_section)

        return sections

    # --------------------------------------------------------
    # Paragraph Parsing
    # --------------------------------------------------------

    def _parse_paragraph(self, line: str) -> StructuredParagraph:
        """
        Parse a single paragraph and detect structural signals.
        """

        bullet = self._is_bullet(line)
        question = self._is_question(line)
        time_marker = self._detect_time_marker(line)

        text = self._remove_bullet_marker(line) if bullet else line

        return StructuredParagraph(
            text=text,
            is_bullet=bullet,
            is_question=question,
            time_marker=time_marker,
        )

    # --------------------------------------------------------
    # Bullet Detection
    # --------------------------------------------------------

    def _is_bullet(self, line: str) -> bool:
        """
        Detect bullet list markers.

        Supported formats:

            - bullet
            * bullet
            • bullet
            1. numbered
            2) numbered
        """

        bullet_patterns = [
            r"^\- ",
            r"^\* ",
            r"^• ",
            r"^\d+\.",
            r"^\d+\)",
        ]

        return any(re.match(pattern, line) for pattern in bullet_patterns)

    def _remove_bullet_marker(self, line: str) -> str:
        """
        Remove bullet prefix from a line.
        """

        return re.sub(r"^(\-|\*|•|\d+\.|\d+\))\s*", "", line).strip()

    # --------------------------------------------------------
    # Question Detection
    # --------------------------------------------------------

    def _is_question(self, line: str) -> bool:
        """
        Detect whether a paragraph represents a question.

        Signals include:

            - question mark
            - question prefix
        """

        if "?" in line:
            return True

        prefixes = [
            "how",
            "what",
            "why",
            "when",
            "where",
            "who",
            "tell me",
            "describe",
        ]

        lowered = line.lower()

        return any(lowered.startswith(p) for p in prefixes)

    # --------------------------------------------------------
    # Time Marker Detection
    # --------------------------------------------------------

    def _detect_time_marker(self, line: str) -> Optional[str]:
        """
        Detect interview timing hints.

        Examples:

            (5 min)
            10 minutes
            ~3 min
        """

        patterns = [
            r"\(\d+\s*min",
            r"\d+\s*minutes",
            r"\d+\s*mins",
        ]

        for pattern in patterns:
            match = re.search(pattern, line.lower())

            if match:
                return match.group()

        return None

    # --------------------------------------------------------
    # Section Header Detection
    # --------------------------------------------------------

    def _is_section_header(self, line: str) -> bool:
        """
        Detect section headers.

        Signals:

            - short line
            - title case
            - no punctuation
        """

        if len(line) > 80:
            return False

        if line.endswith(":"):
            return True

        words = line.split()

        if len(words) <= 6 and line.istitle():
            return True

        return False
