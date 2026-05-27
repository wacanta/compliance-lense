# ComplianceLense

Structured compliance checking between international conventions and national law — going beyond RAG by decomposing legal texts into typed concept slots and comparing them systematically.

## What it does

Traditional AI approaches (RAG, prompting) treat legal texts as flat text and produce essays that are neither reproducible nor comparable across jurisdictions. ComplianceLense takes a different approach:

1. **Structure** — Decompose legal provisions into typed concept slots (Perpetrator, Conduct, Recipient, Advantage, Mens Rea, Mode, Purpose, Beneficiary)
2. **Align** — Match corresponding provisions across documents using embeddings + structural filtering
3. **Assess** — Compare slot by slot: is the national law broader, narrower, matching, or is there a gap?

The result is a structured, reproducible compliance report — not an essay.

## Example

UNCAC Article 15(a) vs UK Bribery Act Section 1:

| Slot | UNCAC | Bribery Act | Result |
|------|-------|-------------|--------|
| Recipient | public official | another person | national broader |
| Purpose | act or refrain from acting | improper performance | different mechanism |
| Mens rea | intentionally | intends to induce | match |
| Mode | directly or indirectly | directly or through third party | match |

## Architecture

```
Legal Text (PDF/JSON)
    ↓
Ontology-based extraction (typed concept slots)
    ↓
Knowledge Graph (LadybugDB)
    ↓
Embedding similarity + structural filtering
    ↓
LLM-based slot comparison (broader/narrower/match/gap)
    ↓
Structured compliance report (JSON)
```

## Setup

### Prerequisites

- Python 3.11+
- [uv](https://github.com/astral-sh/uv) (Python package manager)
- An OpenAI API key

### Installation

```bash
cd backend
uv sync
```

### Configuration

Create a `.env` file in the `backend/` directory:

```
OPENAI_API_KEY=sk-your-key-here
```

### Build the knowledge graph

This ingests the UNCAC and UK Bribery Act JSONs into a LadybugDB graph with embeddings:

```bash
cd backend
uv run python scripts/03_build_graph.py
```

### Run the comparison

Compares UNCAC criminalization provisions against the Bribery Act, slot by slot:

```bash
cd backend
uv run python scripts/04_compare.py
```

The report is saved to `data/structured/compliance_report.json`.

### Run the API

```bash
cd backend
uv run uvicorn app.api:app --reload --port 8000
```

## Project structure

```
backend/
├── app/
│   ├── api.py                 # FastAPI endpoints
│   ├── config.py              # Settings & paths
│   ├── models/
│   │   ├── ontology.py        # Ontology Design Patterns (concept slots)
│   │   └── comparison.py      # Comparison result models
│   └── services/
│       ├── graph.py           # LadybugDB graph service
│       └── comparison.py      # Mapping & slot-by-slot comparison
├── scripts/
│   ├── 03_build_graph.py      # Build graph from structured JSONs
│   └── 04_compare.py          # Run full comparison pipeline
└── data/
    └── reference/
        ├── uncac.json         # Structured UNCAC provisions
        └── bribery_act.json   # Structured UK Bribery Act provisions
```

## Key concepts

**Ontology Design Patterns** — Each type of legal provision (criminalization, prevention, international cooperation) has a pattern with typed concept slots. For criminalization: Perpetrator, Conduct, Recipient, Advantage, Mens Rea, Mode, Purpose, Beneficiary.

**Deontic strength** — Is the provision mandatory ("shall"), recommended ("should"), or optional ("may")?

**Comparison results** — Each slot is compared independently: `match`, `national_broader`, `national_narrower`, `different`, `gap` (UNCAC requires it, national law is silent), or `elaboration` (national law adds something UNCAC doesn't require).

## Built for

This tool was developed as part of a Transparency International AI workshop. The approach can be adapted to any compliance checking scenario where a national law needs to be assessed against an international standard — UNCAC, FATF Recommendations, ISO 37001, EU directives, etc.

## License

MIT
