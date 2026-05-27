
# app/services/graph.py
"""Graph database service using LadybugDB (formerly Kùzu).

Loads structured legal documents (UNCAC, Bribery Act) into a property graph.
Generates and stores embeddings (full_text + composite slot text) on ingestion.
Provides queries for provision lookup, similarity search, and mapping candidates.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import ladybug as lb
from ladybug import QueryResult

from app.utils.llm import generate_embeddings_batch

logger = logging.getLogger(__name__)


# ── Helpers ─────────────────────────────────────────────────


def _single(result: QueryResult | list[QueryResult]) -> QueryResult:
    """Unwrap execute() return to single QueryResult."""
    if isinstance(result, list):
        return result[0]
    return result


def _composite_text(p: dict) -> str:
    """Build embedding-friendly text from pattern slots."""
    pattern = p.get("pattern")
    if not pattern:
        return p.get("title", "")
    parts = [p.get("title", "")]
    for slot, val in pattern.items():
        if val is None:
            continue
        v = val.get("value") if isinstance(val, dict) else val
        if v is None:
            continue
        if isinstance(v, list):
            v = ", ".join(str(x) for x in v)
        parts.append(f"{slot}={v}")
    return "; ".join(parts)


def _provision_params(p: dict, doc_id: str, comp: str, emb_ft: list[float], emb_comp: list[float]) -> dict:
    """Build parameter dict for a Provision CREATE."""
    return {
        "id": p["id"],
        "doc": p.get("document", doc_id),
        "pid": p.get("parent_id") or "",
        "num": p.get("number", ""),
        "para": p.get("paragraph") or "",
        "title": p.get("title", ""),
        "ft": p.get("full_text", ""),
        "ds": p.get("deontic_strength", ""),
        "nf": p.get("normative_force", ""),
        "pt": p.get("pattern_type", ""),
        "pj": json.dumps(p.get("pattern"), ensure_ascii=False) if p.get("pattern") else "",
        "sj": json.dumps(p.get("sanctions"), ensure_ascii=False) if p.get("sanctions") else "",
        "jj": json.dumps(p.get("jurisdiction"), ensure_ascii=False) if p.get("jurisdiction") else "",
        "notes": p.get("notes") or "",
        "comp": comp,
        "emb_ft": emb_ft,
        "emb_comp": emb_comp,
    }


class GraphService:
    """Manages the LadybugDB graph for legal document analysis."""

    def __init__(self, db_path: str | Path | None = None):
        if db_path is None:
            self.db = lb.Database()
        else:
            self.db = lb.Database(str(db_path))
        self.conn = lb.Connection(self.db)

    def _exec(self, query: str, parameters: dict | None = None) -> QueryResult:
        result = self.conn.execute(query, parameters=parameters or {})
        return _single(result)

    # ── Schema ──────────────────────────────────────────────

    def create_schema(self) -> None:
        self._exec(
            "CREATE NODE TABLE Document("
            "  doc_id STRING PRIMARY KEY,"
            "  title STRING,"
            "  doc_type STRING,"
            "  jurisdiction STRING"
            ")"
        )
        self._exec(
            "CREATE NODE TABLE Provision("
            "  id STRING PRIMARY KEY,"
            "  document STRING,"
            "  parent_id STRING,"
            "  number STRING,"
            "  paragraph STRING,"
            "  title STRING,"
            "  full_text STRING,"
            "  deontic_strength STRING,"
            "  normative_force STRING,"
            "  pattern_type STRING,"
            "  pattern_json STRING,"
            "  sanctions_json STRING,"
            "  jurisdiction_json STRING,"
            "  notes STRING,"
            "  composite_text STRING,"
            "  emb_fulltext FLOAT[1536],"
            "  emb_composite FLOAT[1536]"
            ")"
        )
        self._exec(
            "CREATE NODE TABLE DefinedTerm("
            "  id STRING PRIMARY KEY,"
            "  term STRING,"
            "  definition_text STRING,"
            "  source_provision STRING,"
            "  document STRING"
            ")"
        )
        self._exec("CREATE REL TABLE BELONGS_TO(FROM Provision TO Document)")
        self._exec("CREATE REL TABLE HAS_PARENT(FROM Provision TO Provision)")
        self._exec("CREATE REL TABLE CROSS_REFS(FROM Provision TO Provision, ref_article STRING)")
        self._exec("CREATE REL TABLE DEFINES_TERM(FROM DefinedTerm TO Document)")
        self._exec("CREATE REL TABLE TERM_SOURCE(FROM DefinedTerm TO Provision)")
        self._exec("CREATE REL TABLE IMPLEMENTED_BY(FROM Provision TO Provision, mapping_notes STRING, confidence DOUBLE)")
        logger.info("Graph schema created.")

    # ── Ingestion ───────────────────────────────────────────

    def ingest_document(self, doc: dict) -> None:
        """Load a structured legal document JSON into the graph.

        Generates embeddings for all provisions in batch before inserting.
        """
        doc_id = doc["doc_id"]
        provisions = doc.get("provisions", [])

        # ─ Document node ─
        self._exec(
            "CREATE (:Document {doc_id: $id, title: $t, doc_type: $dt, jurisdiction: $j})",
            {"id": doc_id, "t": doc.get("title", ""),
             "dt": doc.get("doc_type", ""), "j": doc.get("jurisdiction", "")},
        )

        # ─ Batch-generate embeddings ─
        full_texts = [p.get("full_text", "") or p.get("title", "") for p in provisions]
        composites = [_composite_text(p) for p in provisions]

        logger.info(f"  Generating embeddings for {len(provisions)} provisions...")
        emb_ft_all = generate_embeddings_batch(full_texts)
        emb_comp_all = generate_embeddings_batch(composites)

        # ─ Provision nodes ─
        for i, p in enumerate(provisions):
            self._exec(
                "CREATE (:Provision {"
                "  id: $id, document: $doc, parent_id: $pid,"
                "  number: $num, paragraph: $para, title: $title,"
                "  full_text: $ft, deontic_strength: $ds,"
                "  normative_force: $nf, pattern_type: $pt,"
                "  pattern_json: $pj, sanctions_json: $sj,"
                "  jurisdiction_json: $jj, notes: $notes,"
                "  composite_text: $comp,"
                "  emb_fulltext: $emb_ft, emb_composite: $emb_comp"
                "})",
                _provision_params(p, doc_id, composites[i], emb_ft_all[i], emb_comp_all[i]),
            )

        # ─ BELONGS_TO edges ─
        for p in provisions:
            self._exec(
                "MATCH (p:Provision {id: $pid}), (d:Document {doc_id: $did}) "
                "CREATE (p)-[:BELONGS_TO]->(d)",
                {"pid": p["id"], "did": doc_id},
            )

        # ─ HAS_PARENT edges ─
        for p in provisions:
            if p.get("parent_id"):
                self._exec(
                    "MATCH (c:Provision {id: $cid}), (par:Provision {id: $pid}) "
                    "CREATE (c)-[:HAS_PARENT]->(par)",
                    {"cid": p["id"], "pid": p["parent_id"]},
                )

        # ─ CROSS_REFS edges ─
        for p in provisions:
            for ref in p.get("cross_references", []):
                self._exec(
                    "MATCH (s:Provision {id: $sid}), (t:Provision) "
                    "WHERE t.document = $doc AND t.number = $num "
                    "AND s.id <> t.id "
                    "CREATE (s)-[:CROSS_REFS {ref_article: $num}]->(t)",
                    {"sid": p["id"], "doc": doc_id, "num": ref},
                )

        # ─ DefinedTerm nodes + edges ─
        for t in doc.get("defined_terms", []):
            tid = f"{doc_id}/{t['term'].replace(' ', '_')}"
            self._exec(
                "CREATE (:DefinedTerm {"
                "  id: $id, term: $term, definition_text: $def,"
                "  source_provision: $sp, document: $doc"
                "})",
                {"id": tid, "term": t["term"],
                 "def": t.get("definition_text", ""),
                 "sp": t.get("source_provision", ""), "doc": doc_id},
            )
            self._exec(
                "MATCH (t:DefinedTerm {id: $tid}), (d:Document {doc_id: $did}) "
                "CREATE (t)-[:DEFINES_TERM]->(d)",
                {"tid": tid, "did": doc_id},
            )
            if t.get("source_provision"):
                self._exec(
                    "MATCH (t:DefinedTerm {id: $tid}), (p:Provision {id: $pid}) "
                    "CREATE (t)-[:TERM_SOURCE]->(p)",
                    {"tid": tid, "pid": t["source_provision"]},
                )

        logger.info(f"Ingested {doc_id}: {len(provisions)} provisions, {len(doc.get('defined_terms', []))} terms.")

    # ── Queries ─────────────────────────────────────────────

    def get_provisions(
        self,
        doc_id: str | None = None,
        pattern_type: str | None = None,
        normative_force: str | None = None,
    ) -> list[dict]:
        clauses: list[str] = []
        params: dict = {}
        if doc_id:
            clauses.append("p.document = $doc")
            params["doc"] = doc_id
        if pattern_type:
            clauses.append("p.pattern_type = $pt")
            params["pt"] = pattern_type
        if normative_force:
            clauses.append("p.normative_force = $nf")
            params["nf"] = normative_force
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        return self._to_dicts(self._exec(f"MATCH (p:Provision){where} RETURN p.*", params))

    def get_provision(self, pid: str) -> dict | None:
        r = self._to_dicts(self._exec("MATCH (p:Provision {id: $id}) RETURN p.*", {"id": pid}))
        return r[0] if r else None

    def get_siblings(self, parent_id: str) -> list[dict]:
        return self._to_dicts(self._exec(
            "MATCH (p:Provision) WHERE p.parent_id = $pid RETURN p.*", {"pid": parent_id}
        ))

    def get_cross_refs(self, pid: str) -> list[dict]:
        return self._to_dicts(self._exec(
            "MATCH (:Provision {id: $id})-[:CROSS_REFS]->(t:Provision) RETURN t.*", {"id": pid}
        ))

    def get_terms(self, doc_id: str) -> list[dict]:
        return self._to_dicts(self._exec(
            "MATCH (t:DefinedTerm) WHERE t.document = $doc RETURN t.*", {"doc": doc_id}
        ))

    # ── Mapping ─────────────────────────────────────────────

    def find_mapping_candidates(self, pattern_type: str, national_doc: str) -> list[dict]:
        """Structural candidates — same pattern_type, no definitions."""
        return self._to_dicts(self._exec(
            "MATCH (u:Provision), (n:Provision) "
            "WHERE u.document = 'UNCAC' AND u.pattern_type = $pt "
            "  AND n.document = $nd AND n.pattern_type = $pt "
            "  AND u.normative_force <> 'definition' "
            "  AND n.normative_force <> 'definition' "
            "RETURN u.id AS uncac_id, u.title AS uncac_title, "
            "  u.deontic_strength AS uncac_deontic, "
            "  n.id AS national_id, n.title AS national_title",
            {"pt": pattern_type, "nd": national_doc},
        ))

    def add_mapping(self, uncac_id: str, national_id: str, notes: str = "", confidence: float = 1.0) -> None:
        self._exec(
            "MATCH (u:Provision {id: $uid}), (n:Provision {id: $nid}) "
            "CREATE (u)-[:IMPLEMENTED_BY {mapping_notes: $n, confidence: $c}]->(n)",
            {"uid": uncac_id, "nid": national_id, "n": notes, "c": confidence},
        )

    def get_mappings(self, uncac_id: str | None = None) -> list[dict]:
        if uncac_id:
            return self._to_dicts(self._exec(
                "MATCH (u:Provision {id: $id})-[r:IMPLEMENTED_BY]->(n:Provision) "
                "RETURN u.id AS uncac_id, n.id AS national_id, r.mapping_notes AS notes, r.confidence AS confidence",
                {"id": uncac_id},
            ))
        return self._to_dicts(self._exec(
            "MATCH (u:Provision)-[r:IMPLEMENTED_BY]->(n:Provision) "
            "RETURN u.id AS uncac_id, n.id AS national_id, r.mapping_notes AS notes, r.confidence AS confidence"
        ))

    def get_unmapped_uncac(self, national_doc: str) -> list[dict]:
        return self._to_dicts(self._exec(
            "MATCH (u:Provision) "
            "WHERE u.document = 'UNCAC' AND u.normative_force <> 'definition' "
            "  AND NOT EXISTS { "
            "    MATCH (u)-[:IMPLEMENTED_BY]->(n:Provision) WHERE n.document = $nd "
            "  } "
            "RETURN u.id, u.title, u.deontic_strength, u.pattern_type",
            {"nd": national_doc},
        ))

    # ── Stats ───────────────────────────────────────────────

    def stats(self) -> dict:
        d = list(self._exec("MATCH (d:Document) RETURN count(d)").get_next())[0]
        p = list(self._exec("MATCH (p:Provision) RETURN count(p)").get_next())[0]
        t = list(self._exec("MATCH (t:DefinedTerm) RETURN count(t)").get_next())[0]
        e = list(self._exec("MATCH ()-[r]->() RETURN count(r)").get_next())[0]
        return {"documents": d, "provisions": p, "defined_terms": t, "edges": e}

    # ── Internal ────────────────────────────────────────────

    def _to_dicts(self, result: QueryResult) -> list[dict]:
        cols = result.get_column_names()
        rows = []
        while result.has_next():
            rows.append(dict(zip(cols, result.get_next())))
        return rows

    def close(self) -> None:
        del self.conn
        del self.db