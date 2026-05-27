# app/api.py
"""FastAPI endpoints for ComplianceLens.

Usage:
    cd backend
    uv run uvicorn app.api:app --reload --port 8000
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.config import settings
from app.services.comparison import ComparisonService
from app.services.graph import GraphService

logger = logging.getLogger(__name__)

DB_PATH = settings.db_dir / "compliance.lbug"
REFERENCE_DIR = settings.data_dir / "reference"
UNCAC_JSON = REFERENCE_DIR / "uncac.json"
BRIBERY_ACT_JSON = REFERENCE_DIR / "bribery_act.json"

gs: GraphService | None = None
cs: ComparisonService | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global gs, cs
    gs = GraphService(DB_PATH)
    cs = ComparisonService(
        gs, top_k=3,
        source_jsons=[UNCAC_JSON, BRIBERY_ACT_JSON],
    )
    logger.info("Services initialized.")
    yield
    if gs:
        gs.close()


app = FastAPI(title="ComplianceLens API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Response models ─────────────────────────────────────────

class ProvisionSummary(BaseModel):
    id: str
    title: str
    number: str
    paragraph: str | None
    deontic_strength: str
    normative_force: str
    pattern_type: str
    document: str

class ProvisionDetail(ProvisionSummary):
    full_text: str
    pattern: dict | None

class CandidateResult(BaseModel):
    id: str
    title: str
    full_text: str
    similarity: float
    pattern_type: str

class SlotComparisonResult(BaseModel):
    slot_name: str
    uncac_value: str | list[str] | None
    national_value: str | list[str] | None
    uncac_conditions: list[str]
    national_conditions: list[str]
    result: str
    reasoning: str | None

class ComparisonResponse(BaseModel):
    uncac_id: str
    national_id: str
    mapping_notes: str | None
    confidence: float
    slot_comparisons: list[SlotComparisonResult]


# ── Endpoints ───────────────────────────────────────────────

@app.get("/provisions", response_model=list[ProvisionSummary])
def list_provisions(doc: str | None = None, pattern_type: str | None = None):
    provs = gs.get_provisions(doc_id=doc, pattern_type=pattern_type)
    return [
        ProvisionSummary(
            id=p["p.id"], title=p["p.title"], number=p["p.number"],
            paragraph=p.get("p.paragraph") or None,
            deontic_strength=p.get("p.deontic_strength", ""),
            normative_force=p.get("p.normative_force", ""),
            pattern_type=p.get("p.pattern_type", ""),
            document=p.get("p.document", ""),
        )
        for p in provs
    ]


@app.get("/provision", response_model=ProvisionDetail)
def get_provision(id: str = Query(...)):
    p = gs.get_provision(id)
    if not p:
        raise HTTPException(404, f"Provision {id} not found")
    return ProvisionDetail(
        id=p["p.id"], title=p["p.title"], full_text=p.get("p.full_text", ""),
        number=p["p.number"], paragraph=p.get("p.paragraph") or None,
        deontic_strength=p.get("p.deontic_strength", ""),
        normative_force=p.get("p.normative_force", ""),
        pattern_type=p.get("p.pattern_type", ""),
        document=p.get("p.document", ""),
        pattern=cs._get_pattern(p["p.id"]) or None,
    )


@app.get("/candidates", response_model=list[CandidateResult])
def search_candidates(
    uncac_id: str = Query(...),
    national_doc: str = "UK_BRIBERY_ACT_2010",
    top_k: int = 5,
):
    old_k = cs.top_k
    cs.top_k = top_k
    try:
        results = cs.find_top_k(uncac_id, national_doc)
    finally:
        cs.top_k = old_k
    return [
        CandidateResult(
            id=c["p.id"], title=c["p.title"],
            full_text=c.get("p.full_text", "")[:500],
            similarity=round(sim, 4),
            pattern_type=c.get("p.pattern_type", ""),
        )
        for c, sim in results
    ]


@app.post("/compare", response_model=ComparisonResponse)
def compare_provisions(
    uncac_id: str = Query(...),
    national_id: str = Query(...),
):
    uncac_prov = gs.get_provision(uncac_id)
    if not uncac_prov:
        raise HTTPException(404, f"UNCAC provision {uncac_id} not found")
    national_prov = gs.get_provision(national_id)
    if not national_prov:
        raise HTTPException(404, f"National provision {national_id} not found")

    national_doc = national_prov.get("p.document", "UK_BRIBERY_ACT_2010")

    top_k = cs.find_top_k(uncac_id, national_doc)
    candidates_for_val = [(c, s) for c, s in top_k if c["p.id"] == national_id]

    confidence = 1.0
    mapping_notes = "Direct comparison requested"
    if candidates_for_val:
        mappings = cs.validate_mappings(uncac_prov, candidates_for_val, national_doc)
        if mappings:
            confidence = mappings[0].get("confidence", 1.0)
            mapping_notes = mappings[0].get("reasoning", "")

    slot_comps = cs.compare_provisions(uncac_prov, national_prov, national_doc)

    return ComparisonResponse(
        uncac_id=uncac_id, national_id=national_id,
        mapping_notes=mapping_notes, confidence=confidence,
        slot_comparisons=[
            SlotComparisonResult(
                slot_name=s.slot_name,
                uncac_value=s.uncac_value, national_value=s.national_value,
                uncac_conditions=s.uncac_conditions,
                national_conditions=s.national_conditions,
                result=s.result.value, reasoning=s.reasoning,
            )
            for s in slot_comps
        ],
    )


@app.get("/stats")
def get_stats():
    return gs.stats()