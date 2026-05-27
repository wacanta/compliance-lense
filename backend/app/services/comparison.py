
# app/services/comparison.py
"""Comparison service: maps UNCAC provisions to national law and compares slot-by-slot.

Pipeline per UNCAC provision:
  1. Structural filter (same pattern_type, no definitions)
  2. Embedding similarity → top-K candidates
  3. Mapping LLM → confirmed IMPLEMENTED_BY edges
  4. Comparison LLM → slot-by-slot with reasoning (values + slot names explicit)
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import numpy as np

from app.models.comparison import (
    ComparisonResult,
    ComplianceReport,
    ProvisionComparison,
    ProvisionMapping,
    SlotComparison,
)
from app.services.graph import GraphService
from app.utils.llm import call_llm_json, call_llm_json_validated

logger = logging.getLogger(__name__)

# ── Slot definitions per pattern type ───────────────────────

SLOTS_BY_PATTERN: dict[str, list[str]] = {
    "criminalization": [
        "perpetrator", "conduct", "recipient", "advantage",
        "mens_rea", "mode", "purpose", "beneficiary",
    ],
    "institutional": [
        "institution", "mandate", "independence", "resources",
        "powers", "reporting", "accountability",
    ],
    "protection": [
        "protected_person", "protected_action",
        "prohibited_retaliation", "remedy", "qualifying_conditions",
    ],
    "cooperation": [
        "mechanism", "requesting_state", "requested_state",
        "preconditions", "grounds_for_refusal", "procedures",
    ],
    "asset_recovery": [
        "asset_type", "asset_status", "mechanism",
        "preconditions", "procedures", "return_conditions",
    ],
}

VALID_RESULTS = [e.value for e in ComparisonResult]

# ── Prompts ─────────────────────────────────────────────────

MAPPING_SYSTEM = (
    "You are a legal compliance analyst mapping international treaty "
    "requirements to national legislation. Respond ONLY with valid JSON."
)

MAPPING_PROMPT = """\
UNCAC Provision: {uncac_title} [{uncac_id}]
Deontic: {uncac_deontic}
Text: {uncac_text}

Slots:
{uncac_slots}

Relevant defined terms (UNCAC):
{uncac_terms}

---
Candidate national provisions:

{candidates_text}

Relevant defined terms (national law):
{national_terms}

---

Which candidates actually implement this SPECIFIC UNCAC provision?
Be strict: a provision "implements" an UNCAC article only if it criminalizes
the SAME type of offense (e.g. active bribery maps to active bribery,
not to passive bribery or abuse of functions).
Do NOT map provisions that merely share some keywords but address a
fundamentally different type of conduct.
If none match, return an empty list.

Return JSON:
{{"mappings": [{{"national_id": "...", "confidence": 0.0-1.0, "reasoning": "..."}}]}}
"""

COMPARISON_SYSTEM = (
    "You are a legal compliance analyst comparing treaty requirements "
    "against national law, slot by slot. Respond ONLY with valid JSON."
)

COMPARISON_PROMPT = """\
Compare UNCAC provision [{uncac_id}] "{uncac_title}" (deontic: {uncac_deontic})
against national provision [{national_id}] "{national_title}".

Relevant defined terms (UNCAC):
{uncac_terms}

Relevant defined terms (national law):
{national_terms}

---

Below is the comparison table. Each row is one slot with the UNCAC value and the
national value already extracted. "[not specified]" means the provision does not
address this aspect.

{comparison_table}

---

INSTRUCTIONS:
- Return exactly one judgment per row in the table above.
- Use ONLY the slot names shown in the table. Do NOT invent new ones.
- The values shown above are AUTHORITATIVE — do not second-guess them.
  Pay close attention to defined terms — they expand the meaning of slot values
  (e.g. "foreign public official" in S.6 includes officials of public international
  organisations through the definition in S.6(5)(c)).
- For each slot, decide the result:
  "match" — same scope
  "national_broader" — national covers more than UNCAC requires
  "national_narrower" — national covers less than UNCAC requires
  "different" — both address it but with a structurally different mechanism
  "gap" — UNCAC specifies a requirement, national is [not specified]
  "elaboration" — UNCAC is [not specified], national adds detail
  "not_applicable" — both are [not specified]

Return ONLY this JSON — no values, no conditions, just the judgment:
{{"comparisons": [
  {{"slot_name": "...", "result": "...", "reasoning": "One sentence why."}}
]}}
"""


# ── Service ─────────────────────────────────────────────────


class ComparisonService:
    def __init__(
        self,
        graph: GraphService,
        top_k: int = 3,
        source_jsons: list[str | Path] | None = None,
    ):
        self.graph = graph
        self.top_k = top_k
        self._terms_cache: dict[str, str] = {}
        # Cache patterns from original JSON files (bypasses LadybugDB string mangling)
        self._pattern_cache: dict[str, dict] = {}
        for path in source_jsons or []:
            self._load_patterns(Path(path))

    def _load_patterns(self, path: Path) -> None:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        for p in doc.get("provisions", []):
            self._pattern_cache[p["id"]] = p.get("pattern") or {}

    def _get_pattern(self, provision_id: str) -> dict:
        return self._pattern_cache.get(provision_id, {})

    def _terms_text(self, doc_id: str) -> str:
        if doc_id not in self._terms_cache:
            terms = self.graph.get_terms(doc_id)
            if not terms:
                self._terms_cache[doc_id] = "(none)"
            else:
                lines = []
                for t in terms:
                    name = t.get("t.term", "")
                    defn = t.get("t.definition_text", "")
                    lines.append(f"  {name}: {defn[:300]}")
                self._terms_cache[doc_id] = "\n".join(lines)
        return self._terms_cache[doc_id]

    # ── Step 1+2: Structural filter + similarity ────────────

    def find_top_k(
        self, uncac_id: str, national_doc: str
    ) -> list[tuple[dict, float]]:
        uncac = self.graph.get_provision(uncac_id)
        if not uncac:
            return []

        candidates = self.graph.get_provisions(
            doc_id=national_doc,
            pattern_type=uncac.get("p.pattern_type"),
        )
        candidates = [
            c for c in candidates if c.get("p.normative_force") != "definition"
        ]

        uncac_emb = uncac.get("p.emb_composite")
        if not uncac_emb:
            return []

        scored = []
        for c in candidates:
            c_emb = c.get("p.emb_composite")
            if c_emb:
                sim = _cosine(uncac_emb, c_emb)
                scored.append((c, float(sim)))

        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[: self.top_k]

    # ── Step 3: Mapping LLM ─────────────────────────────────

    def validate_mappings(
        self, uncac_prov: dict, candidates: list[tuple[dict, float]], national_doc: str
    ) -> list[dict]:
        uncac_slots = _format_pattern(self._get_pattern(uncac_prov["p.id"]))

        cand_parts = []
        for c, sim in candidates:
            cand_parts.append(
                f"[{c['p.id']}] {c['p.title']} (similarity={sim:.3f})\n"
                f"  Text: {c.get('p.full_text', '')[:500]}\n"
                f"  Slots:\n{_format_pattern(self._get_pattern(c['p.id']))}"
            )

        prompt = MAPPING_PROMPT.format(
            uncac_id=uncac_prov["p.id"],
            uncac_title=uncac_prov["p.title"],
            uncac_deontic=uncac_prov.get("p.deontic_strength", ""),
            uncac_text=uncac_prov.get("p.full_text", "")[:1000],
            uncac_slots=uncac_slots,
            uncac_terms=self._terms_text("UNCAC"),
            candidates_text="\n\n".join(cand_parts),
            national_terms=self._terms_text(national_doc),
        )

        result = call_llm_json(prompt, system=MAPPING_SYSTEM)
        return result.get("mappings", [])

    # ── Step 4: Comparison LLM ──────────────────────────────

    def compare_provisions(
        self, uncac_prov: dict, national_prov: dict, national_doc: str
    ) -> list[SlotComparison]:
        pattern_type = uncac_prov.get("p.pattern_type", "criminalization")
        valid_slots = SLOTS_BY_PATTERN.get(pattern_type, [])

        uncac_pattern = self._get_pattern(uncac_prov["p.id"])
        national_pattern = self._get_pattern(national_prov["p.id"])

        table = _build_comparison_table(
            uncac_pattern, national_pattern, pattern_type,
        )

        prompt = COMPARISON_PROMPT.format(
            uncac_id=uncac_prov["p.id"],
            uncac_title=uncac_prov["p.title"],
            uncac_deontic=uncac_prov.get("p.deontic_strength", ""),
            national_id=national_prov["p.id"],
            national_title=national_prov["p.title"],
            uncac_terms=self._terms_text("UNCAC"),
            national_terms=self._terms_text(national_doc),
            comparison_table=table,
        )

        def _validate(data: Any) -> Any:
            comps = data.get("comparisons", [])
            for c in comps:
                c["result"] = c.get("result", "").replace(" ", "_").lower()
            returned = set()
            for c in comps:
                sn = c.get("slot_name")
                if sn not in valid_slots:
                    raise ValueError(
                        f"Invalid slot_name '{sn}'. Must be one of: {valid_slots}"
                    )
                returned.add(sn)
                r = c.get("result")
                if r not in VALID_RESULTS:
                    raise ValueError(
                        f"Invalid result '{r}' for slot '{sn}'. Must be one of: {VALID_RESULTS}"
                    )
            # Auto-fill missing slots
            for slot in valid_slots:
                if slot not in returned:
                    u_val = _extract_value(uncac_pattern.get(slot))
                    n_val = _extract_value(national_pattern.get(slot))
                    both_empty = (u_val == "[not specified]" and n_val == "[not specified]")
                    comps.append({
                        "slot_name": slot,
                        "result": "not_applicable" if both_empty else "gap",
                        "reasoning": "Auto-filled: neither side specifies." if both_empty
                            else "Auto-filled: LLM did not return judgment for this slot.",
                    })
            data["comparisons"] = comps
            return data

        result = call_llm_json_validated(
            prompt, validate_fn=_validate, system=COMPARISON_SYSTEM,
        )

        # Merge LLM judgments with authoritative values from pattern cache
        comparisons = []
        for c in result.get("comparisons", []):
            slot = c["slot_name"]
            u_slot = uncac_pattern.get(slot)
            n_slot = national_pattern.get(slot)
            try:
                comparisons.append(
                    SlotComparison(
                        slot_name=slot,
                        uncac_value=_extract_raw_value(u_slot),
                        uncac_conditions=_extract_conditions(u_slot),
                        uncac_exceptions=_extract_exceptions(u_slot),
                        national_value=_extract_raw_value(n_slot),
                        national_conditions=_extract_conditions(n_slot),
                        national_exceptions=_extract_exceptions(n_slot),
                        result=ComparisonResult(c["result"]),
                        reasoning=c.get("reasoning"),
                    )
                )
            except (KeyError, ValueError) as e:
                logger.warning(f"Skipping bad slot comparison: {e}")
        return comparisons

    # ── Full pipeline ───────────────────────────────────────

    def run(
        self,
        national_doc: str = "UK_BRIBERY_ACT_2010",
        national_jurisdiction: str = "UK",
        limit: int | None = None,
        pattern_types: list[str] | None = None,
    ) -> ComplianceReport:
        uncac_provs = self.graph.get_provisions(doc_id="UNCAC")
        uncac_provs = [
            p for p in uncac_provs if p.get("p.normative_force") != "definition"
        ]
        if pattern_types:
            uncac_provs = [
                p for p in uncac_provs if p.get("p.pattern_type") in pattern_types
            ]
        if limit:
            uncac_provs = uncac_provs[:limit]
            logger.info(f"Limited to {limit} UNCAC provisions.")

        provision_comparisons: list[ProvisionComparison] = []
        unmapped_uncac: list[str] = []

        for u in uncac_provs:
            uid = u["p.id"]
            logger.info(f"Processing {uid}...")

            top_k = self.find_top_k(uid, national_doc)
            if not top_k:
                logger.info(f"  No candidates for {uid}")
                unmapped_uncac.append(uid)
                continue

            sim_str = ", ".join(f"{c['p.id']}({s:.2f})" for c, s in top_k)
            logger.info(f"  Top-{len(top_k)}: {sim_str}")

            mappings = self.validate_mappings(u, top_k, national_doc)
            if not mappings:
                logger.info(f"  LLM: no valid mappings")
                unmapped_uncac.append(uid)
                continue

            for m in mappings:
                nid = m["national_id"]
                conf = m.get("confidence", 1.0)
                logger.info(f"  Mapped → {nid} (conf={conf})")

                self.graph.add_mapping(uid, nid, m.get("reasoning", ""), conf)

                national_prov = self.graph.get_provision(nid)
                if not national_prov:
                    logger.warning(f"  National provision {nid} not found")
                    continue

                slot_comps = self.compare_provisions(u, national_prov, national_doc)
                gaps = sum(1 for s in slot_comps if s.result == ComparisonResult.GAP)
                broader = sum(1 for s in slot_comps if s.result == ComparisonResult.NATIONAL_BROADER)
                narrower = sum(1 for s in slot_comps if s.result == ComparisonResult.NATIONAL_NARROWER)
                logger.info(f"  {len(slot_comps)} slots: {gaps} gaps, {broader} broader, {narrower} narrower")

                provision_comparisons.append(
                    ProvisionComparison(
                        mapping=ProvisionMapping(
                            uncac_provision_id=uid,
                            national_provision_ids=[nid],
                            mapping_notes=m.get("reasoning"),
                        ),
                        uncac_title=u["p.title"],
                        uncac_deontic=u.get("p.deontic_strength", ""),
                        pattern_type=u.get("p.pattern_type", ""),
                        slot_comparisons=slot_comps,
                    )
                )

        # Unmapped national provisions
        all_national = self.graph.get_provisions(doc_id=national_doc)
        mapped_nids = {
            nid
            for pc in provision_comparisons
            for nid in pc.mapping.national_provision_ids
        }
        unmapped_national = [
            p["p.id"]
            for p in all_national
            if p["p.id"] not in mapped_nids
            and p.get("p.normative_force") != "definition"
        ]

        report = ComplianceReport(
            uncac_doc_id="UNCAC",
            national_doc_id=national_doc,
            national_jurisdiction=national_jurisdiction,
            provision_comparisons=provision_comparisons,
            unmapped_uncac=unmapped_uncac,
            unmapped_national=unmapped_national,
        )

        s = report.summary()
        logger.info(f"\n{'='*50}")
        logger.info(f"Compliance Report: {national_jurisdiction} vs UNCAC")
        logger.info(f"  Provisions compared: {s['provisions_compared']}")
        logger.info(f"  Mandatory compliant: {s['mandatory_compliant']}/{s['mandatory_total']}")
        logger.info(f"  Total gaps:    {s['total_gaps']}")
        logger.info(f"  Total narrower: {s['total_narrower']}")
        logger.info(f"  Total broader:  {s['total_broader']}")
        logger.info(f"  Unmapped UNCAC: {s['unmapped_uncac_provisions']}")

        return report


# ── Helpers ─────────────────────────────────────────────────


def _cosine(a: list[float], b: list[float]) -> float:
    va, vb = np.array(a), np.array(b)
    denom = np.linalg.norm(va) * np.linalg.norm(vb)
    if denom == 0:
        return 0.0
    return float(np.dot(va, vb) / denom)


def _safe_parse(raw: Any) -> dict:
    """Parse pattern JSON, handling edge cases from LadybugDB."""
    if not raw:
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        pass
    # LadybugDB may return Python repr with single quotes
    try:
        import ast
        result = ast.literal_eval(raw)
        if isinstance(result, dict):
            return result
    except (ValueError, SyntaxError):
        pass
    logger.warning(f"Could not parse pattern_json: {str(raw)[:100]}")
    return {}


def _extract_raw_value(slot: Any) -> str | list[str] | None:
    """Pull raw value from a slot for SlotComparison model."""
    if slot is None:
        return None
    if isinstance(slot, dict):
        v = slot.get("value")
        return v  # str, list[str], or None
    return str(slot)


def _extract_value(slot: Any) -> str:
    """Pull display value from a slot (which may be None, a dict, or a raw value)."""
    if slot is None:
        return "[not specified]"
    if isinstance(slot, dict):
        v = slot.get("value")
        if v is None:
            return "[not specified]"
        if isinstance(v, list):
            return ", ".join(str(x) for x in v)
        return str(v)
    return str(slot)


def _extract_conditions(slot: Any) -> list[str]:
    if isinstance(slot, dict):
        return slot.get("conditions", [])
    return []


def _extract_exceptions(slot: Any) -> list[str]:
    if isinstance(slot, dict):
        return slot.get("exceptions", [])
    return []


def _build_comparison_table(
    uncac: dict, national: dict, pattern_type: str
) -> str:
    """Build an explicit side-by-side table for the LLM."""
    slots = SLOTS_BY_PATTERN.get(pattern_type, [])

    lines = [
        f"| {'Slot':<20} | {'UNCAC value':<50} | {'National value':<50} |",
        f"|{'-'*22}|{'-'*52}|{'-'*52}|",
    ]
    for slot in slots:
        u_val = _extract_value(uncac.get(slot))
        n_val = _extract_value(national.get(slot))
        lines.append(f"| {slot:<20} | {u_val:<50} | {n_val:<50} |")

        # Add conditions/exceptions as sub-rows if present
        u_cond = _extract_conditions(uncac.get(slot))
        n_cond = _extract_conditions(national.get(slot))
        u_exc = _extract_exceptions(uncac.get(slot))
        n_exc = _extract_exceptions(national.get(slot))

        if u_cond or n_cond:
            uc = "; ".join(u_cond) if u_cond else ""
            nc = "; ".join(n_cond) if n_cond else ""
            lines.append(f"|   {'conditions':<18} | {uc:<50} | {nc:<50} |")
        if u_exc or n_exc:
            ue = "; ".join(u_exc) if u_exc else ""
            ne = "; ".join(n_exc) if n_exc else ""
            lines.append(f"|   {'exceptions':<18} | {ue:<50} | {ne:<50} |")

    return "\n".join(lines)


def _format_pattern(pattern: dict) -> str:
    """Format a pattern dict for the mapping prompt (single-side view)."""
    if not pattern:
        return "(no pattern)"
    lines = []
    for slot, val in pattern.items():
        v = _extract_value(val)
        line = f"  {slot}: {v}"
        conds = _extract_conditions(val)
        excs = _extract_exceptions(val)
        if conds:
            line += f"  | conditions: {conds}"
        if excs:
            line += f"  | exceptions: {excs}"
        lines.append(line)
    return "\n".join(lines)


def _format_slots(pattern_json: str) -> str:
    """Format slots for the mapping prompt (single-side view)."""
    if not pattern_json:
        return "(no pattern)"
    pattern = _safe_parse(pattern_json)
    if not pattern:
        return "(invalid pattern)"

    lines = []
    for slot, val in pattern.items():
        if val is None:
            lines.append(f"  {slot}: [not specified]")
            continue
        if isinstance(val, dict):
            v = val.get("value", "")
            if isinstance(v, list):
                v = ", ".join(str(x) for x in v)
            line = f"  {slot}: {v}"
            if val.get("conditions"):
                line += f"  | conditions: {val['conditions']}"
            if val.get("exceptions"):
                line += f"  | exceptions: {val['exceptions']}"
            if val.get("original_text"):
                line += f"  | original: \"{val['original_text']}\""
            lines.append(line)
        else:
            lines.append(f"  {slot}: {val}")
    return "\n".join(lines)