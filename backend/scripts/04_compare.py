# scripts/04_compare.py
"""Run the full UNCAC vs Bribery Act comparison pipeline.

Usage:
    cd backend
    uv run python scripts/04_compare.py

Requires: graph already built (03_build_graph.py), OPENAI_API_KEY in .env.
"""

import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.config import settings
from app.services.comparison import ComparisonService
from app.services.graph import GraphService

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger(__name__)

DB_PATH = settings.db_dir / "compliance.lbug"
OUTPUT_PATH = settings.structured_dir / "compliance_report.json"


REFERENCE_DIR = settings.data_dir / "reference"
UNCAC_JSON = REFERENCE_DIR / "uncac.json"
BRIBERY_ACT_JSON = REFERENCE_DIR / "bribery_act.json"


def main():
    if not DB_PATH.exists():
        logger.error(f"Graph not found: {DB_PATH}")
        logger.error("  → Run scripts/03_build_graph.py first")
        sys.exit(1)

    gs = GraphService(DB_PATH)
    cs = ComparisonService(
        gs,
        top_k=3,
        source_jsons=[UNCAC_JSON, BRIBERY_ACT_JSON],
    )
    report = cs.run(
        national_doc="UK_BRIBERY_ACT_2010",
        national_jurisdiction="UK",
        limit=10,
        pattern_types=["criminalization"],
    )

    # Save report
    settings.ensure_dirs()
    OUTPUT_PATH.write_text(
        report.model_dump_json(indent=2),
        encoding="utf-8",
    )
    logger.info(f"\nReport saved: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()