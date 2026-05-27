"""Script: Parse both PDFs and cache the results.

Usage:
    cd backend
    uv run python scripts/01_parse_pdfs.py
"""

import logging
import sys
from pathlib import Path

# Add parent dir so we can import app.*
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.config import settings
from app.services.parsing import load_parsed, parse_pdf, save_parsed

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger(__name__)


def main():
    settings.ensure_dirs()

    pdfs = [
        (settings.pdf_dir / settings.uncac_pdf, settings.parsed_dir / "uncac_parsed.json"),
        (settings.pdf_dir / settings.bribery_act_pdf, settings.parsed_dir / "bribery_act_parsed.json"),
    ]

    for pdf_path, output_path in pdfs:
        # Skip if already parsed
        if output_path.exists():
            logger.info(f"Already parsed: {output_path.name} — loading cached version")
            doc = load_parsed(output_path)
            _print_summary(doc)
            continue

        if not pdf_path.exists():
            logger.warning(f"PDF not found: {pdf_path}")
            logger.warning(f"  → Put the file in {settings.pdf_dir}/")
            continue

        doc = parse_pdf(pdf_path)
        save_parsed(doc, output_path)
        _print_summary(doc)

    logger.info("\nDone! Check backend/data/parsed/ for the JSON files.")


def _print_summary(doc):
    """Print a quick summary of the parsed document."""
    total_blocks = sum(len(p.blocks) for p in doc.pages)
    headings = sum(
        1 for p in doc.pages for b in p.blocks if b.block_type == "heading"
    )
    logger.info(f"\n  {doc.filename}")
    logger.info(f"  Pages:    {doc.total_pages}")
    logger.info(f"  Blocks:   {total_blocks}")
    logger.info(f"  Headings: {headings}")
    # Show first few headings as sanity check
    logger.info(f"  First headings found:")
    count = 0
    for page in doc.pages:
        for block in page.blocks:
            if block.block_type == "heading" and count < 8:
                logger.info(f"    p.{block.page}: {block.text[:80]}")
                count += 1


if __name__ == "__main__":
    main()