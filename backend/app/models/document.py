"""Pydantic models for Step 1: Parsed PDF output."""

from pydantic import BaseModel


class BoundingBox(BaseModel):
    """Coordinates of a text block on a PDF page (top-left origin)."""
    x0: float   # left
    y0: float   # top
    x1: float   # right
    y1: float   # bottom


class ParsedBlock(BaseModel):
    """A single text block extracted from the PDF."""
    text: str
    page: int                    # 0-indexed page number
    bbox: BoundingBox
    block_type: str = "text"     # "text" | "heading" | "table" | "list"
    font_size: float | None = None
    is_bold: bool = False


class ParsedPage(BaseModel):
    """All blocks on a single page."""
    page_number: int
    width: float
    height: float
    blocks: list[ParsedBlock]


class ParsedDocument(BaseModel):
    """Complete parsed PDF — the output of Step 1."""
    filename: str
    total_pages: int
    pages: list[ParsedPage]

    @property
    def full_text(self) -> str:
        """Concatenate all text blocks."""
        parts = []
        for page in self.pages:
            for block in page.blocks:
                parts.append(block.text)
        return "\n".join(parts)

    def blocks_iter(self):
        """Iterate over all blocks across all pages."""
        for page in self.pages:
            for block in page.blocks:
                yield block