"""Step 1: Parse PDFs into structured text with bounding boxes.

Uses PyMuPDF (fitz) to extract text blocks with their exact coordinates,
font info, and page layout. This is the foundation for everything else —
the bounding boxes let us highlight source passages in the UI later.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import fitz  # pymupdf

from app.models.document import (
    BoundingBox,
    ParsedBlock,
    ParsedDocument,
    ParsedPage,
)

logger = logging.getLogger(__name__)


def _classify_block(block_text: str, font_size: float, is_bold: bool, avg_font_size: float) -> str:
    """Heuristic: classify a text block as heading, text, or list."""
    stripped = block_text.strip()

    # Headings: significantly larger font or bold + short
    if font_size > avg_font_size * 1.2 and len(stripped) < 200:
        return "heading"
    if is_bold and len(stripped) < 150:
        return "heading"

    # List items
    if stripped and stripped[0] in ("•", "-", "–", "—"):
        return "list"
    # Numbered sub-items like (a), (b), (i), (ii)
    if len(stripped) > 2 and stripped[0] == "(" and stripped[2] == ")":
        return "list"

    return "text"


def _extract_blocks(page: Any) -> list[dict[str, Any]]:
    """Extract raw block dicts from a page. Wrapper to help Pylance."""
    raw: dict[str, Any] = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)
    return raw.get("blocks", [])


def _get_avg_font_size(page: Any) -> float:
    """Calculate average font size on a page for relative heading detection."""
    sizes: list[float] = []
    for b in _extract_blocks(page):
        if b.get("type") != 0:  # skip images
            continue
        for line in b.get("lines", []):
            for span in line.get("spans", []):
                if span.get("text", "").strip():
                    sizes.append(span["size"])
    return sum(sizes) / len(sizes) if sizes else 12.0


def parse_page(page: Any, page_idx: int, avg_font_size: float) -> ParsedPage:
    """Extract all text blocks from a single PDF page."""
    parsed_blocks: list[ParsedBlock] = []

    for block in _extract_blocks(page):
        if block.get("type") != 0:  # skip image blocks
            continue

        # Collect text and font info from all spans in this block
        texts: list[str] = []
        font_sizes: list[float] = []
        bold_count = 0
        total_spans = 0

        for line in block.get("lines", []):
            line_texts: list[str] = []
            for span in line.get("spans", []):
                txt: str = span.get("text", "")
                if txt.strip():
                    line_texts.append(txt)
                    font_sizes.append(span["size"])
                    total_spans += 1
                    if "bold" in span.get("font", "").lower():
                        bold_count += 1
            if line_texts:
                texts.append("".join(line_texts))

        full_text = "\n".join(texts).strip()
        if not full_text:
            continue

        avg_size = sum(font_sizes) / len(font_sizes) if font_sizes else 12.0
        is_bold = (bold_count / total_spans) > 0.5 if total_spans else False

        raw_bbox = block["bbox"]
        bbox = BoundingBox(
            x0=raw_bbox[0],
            y0=raw_bbox[1],
            x1=raw_bbox[2],
            y1=raw_bbox[3],
        )

        block_type = _classify_block(full_text, avg_size, is_bold, avg_font_size)

        parsed_blocks.append(ParsedBlock(
            text=full_text,
            page=page_idx,
            bbox=bbox,
            block_type=block_type,
            font_size=round(avg_size, 1),
            is_bold=is_bold,
        ))

    rect = page.rect
    return ParsedPage(
        page_number=page_idx,
        width=rect.width,
        height=rect.height,
        blocks=parsed_blocks,
    )


def parse_pdf(pdf_path: Path) -> ParsedDocument:
    """Parse a PDF file into structured blocks with bounding boxes.

    Args:
        pdf_path: Path to the PDF file.

    Returns:
        ParsedDocument with all pages, blocks, and coordinates.
    """
    logger.info(f"Parsing PDF: {pdf_path.name}")
    doc = fitz.open(pdf_path)

    # First pass: get global average font size for heading detection
    all_sizes: list[float] = []
    for page in doc:
        for block in _extract_blocks(page):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    if span.get("text", "").strip():
                        all_sizes.append(span["size"])

    global_avg_font = sum(all_sizes) / len(all_sizes) if all_sizes else 12.0
    logger.info(f"  Average font size: {global_avg_font:.1f}")

    # Second pass: extract blocks
    pages: list[ParsedPage] = []
    for page_idx in range(len(doc)):
        page = doc[page_idx]
        parsed_page = parse_page(page, page_idx, global_avg_font)
        pages.append(parsed_page)
        block_count = len(parsed_page.blocks)
        if block_count > 0:
            logger.debug(f"  Page {page_idx}: {block_count} blocks")

    total_blocks = sum(len(p.blocks) for p in pages)
    logger.info(f"  Done: {len(pages)} pages, {total_blocks} blocks")

    doc.close()

    return ParsedDocument(
        filename=pdf_path.name,
        total_pages=len(pages),
        pages=pages,
    )


def save_parsed(parsed: ParsedDocument, output_path: Path) -> None:
    """Save parsed document as JSON for caching."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        parsed.model_dump_json(indent=2),
        encoding="utf-8",
    )
    logger.info(f"Saved parsed output to {output_path}")


def load_parsed(path: Path) -> ParsedDocument:
    """Load a previously parsed document from JSON."""
    data = json.loads(path.read_text(encoding="utf-8"))
    return ParsedDocument.model_validate(data)