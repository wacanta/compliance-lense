# scripts/03_build_graph.py
"""Build the LadybugDB graph from structured UNCAC + Bribery Act JSONs.

Usage:
    cd backend
    uv run python scripts/03_build_graph.py

Deletes any existing graph and rebuilds from scratch.
"""

import json
import logging
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.config import settings
from app.services.graph import GraphService

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger(__name__)

DB_PATH = settings.db_dir / "compliance.lbug"

REFERENCE_DIR = settings.data_dir / "reference"
UNCAC_JSON = REFERENCE_DIR / "uncac.json"
BRIBERY_ACT_JSON = REFERENCE_DIR / "bribery_act.json"


def main():
    settings.ensure_dirs()

    # Check input files exist
    for path in [UNCAC_JSON, BRIBERY_ACT_JSON]:
        if not path.exists():
            logger.error(f"Missing: {path}")
            logger.error(f"  → Place structured JSONs in {REFERENCE_DIR}/")
            sys.exit(1)

    # Fresh start — delete existing DB
    if DB_PATH.exists():
        logger.info(f"Removing existing graph: {DB_PATH}")
        if DB_PATH.is_dir():
            shutil.rmtree(DB_PATH)
        else:
            DB_PATH.unlink()

    # Build graph
    gs = GraphService(DB_PATH)
    gs.create_schema()

    # Ingest UNCAC
    logger.info(f"\nLoading {UNCAC_JSON.name}...")
    with open(UNCAC_JSON, encoding="utf-8") as f:
        uncac = json.load(f)
    gs.ingest_document(uncac)

    # Ingest Bribery Act
    logger.info(f"\nLoading {BRIBERY_ACT_JSON.name}...")
    with open(BRIBERY_ACT_JSON, encoding="utf-8") as f:
        bribery = json.load(f)
    gs.ingest_document(bribery)

    # Print stats
    s = gs.stats()
    logger.info(f"\n{'='*40}")
    logger.info(f"Graph built: {DB_PATH}")
    logger.info(f"  Documents:     {s['documents']}")
    logger.info(f"  Provisions:    {s['provisions']}")
    logger.info(f"  Defined terms: {s['defined_terms']}")
    logger.info(f"  Edges:         {s['edges']}")

    # Quick sanity checks
    logger.info(f"\n--- Criminalization provisions ---")
    crim = gs.get_provisions(pattern_type="criminalization")
    uncac_crim = [p for p in crim if p.get("p.document") == "UNCAC"]
    ukba_crim = [p for p in crim if p.get("p.document") == "UK_BRIBERY_ACT_2010"]
    logger.info(f"  UNCAC:       {len(uncac_crim)}")
    logger.info(f"  Bribery Act: {len(ukba_crim)}")

    logger.info(f"\n--- Mapping candidates (criminalization) ---")
    candidates = gs.find_mapping_candidates("criminalization", "UK_BRIBERY_ACT_2010")
    logger.info(f"  {len(candidates)} pairs found")
    for c in candidates[:5]:
        logger.info(f"    {c['uncac_id']} ↔ {c['national_id']}")
    if len(candidates) > 5:
        logger.info(f"    ... and {len(candidates) - 5} more")

    logger.info("\nDone.")


if __name__ == "__main__":
    main()