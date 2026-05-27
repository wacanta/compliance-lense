"""Ontology for UNCAC compliance analysis.

One ontology with Ontology Design Patterns (ODPs) covering all UNCAC chapters.
Each pattern defines typed concept slots for a category of provisions.
Slots can be empty (None) — that IS the data: UNCAC leaves room for national
elaboration wherever it doesn't specify.

Patterns:
    CriminalizationPattern — Ch. III offences (Art. 15-25)
    InstitutionalPattern   — Ch. II bodies & systems (Art. 5-14, 36)
    ProtectionPattern      — Ch. III witness/whistleblower (Art. 32-33)
    CooperationPattern     — Ch. IV mutual assistance (Art. 43-50)
    AssetRecoveryPattern   — Ch. V recovery mechanisms (Art. 51-59)

Shared concepts (DeonticStrength, NormativeForce, Jurisdiction, Sanction)
are used across all patterns.

Sanctions live on the Provision level (SanctionDetail), not inside patterns.
This avoids duplication and gives national laws a structured place for
penalty specifics (imprisonment years, fine amounts) while UNCAC's
qualitative requirements ("effective, proportionate, dissuasive") go in
SanctionDetail.details.
"""

from __future__ import annotations

from enum import Enum
from typing import Annotated, Union

from pydantic import BaseModel, Field


# ── Shared enums ──────────────────────────────────────────────

class DeonticStrength(str, Enum):
    """How binding is the provision? Applies to both treaties and national law."""
    MANDATORY = "mandatory"          # UNCAC: "shall" / National: "is guilty of", "must"
    RECOMMENDED = "recommended"      # UNCAC: "shall consider" / National: "should"
    OPTIONAL = "optional"            # UNCAC: "may" / National: "may"


class NormativeForce(str, Enum):
    """What kind of norm is it? Unified labels for both UNCAC and national law."""
    PROHIBITION = "prohibition"      # criminalizes conduct
    OBLIGATION = "obligation"        # requires positive action
    PERMISSION = "permission"        # allows something
    DEFINITION = "definition"        # defines scope of a term
    EXCEPTION = "exception"          # carves out from a prohibition/obligation


class PatternType(str, Enum):
    """Which ODP pattern a provision uses."""
    CRIMINALIZATION = "criminalization"
    INSTITUTIONAL = "institutional"
    PROTECTION = "protection"
    COOPERATION = "cooperation"
    ASSET_RECOVERY = "asset_recovery"


# ── Core building block ──────────────────────────────────────

class ConceptSlot(BaseModel):
    """A single typed concept within a provision.

    The value is the normalized content. Conditions and exceptions
    capture the rule logic embedded in this concept — they determine
    the effective scope.

    None value = not specified (UNCAC leaves room, or national law
    doesn't address this aspect).
    """
    value: str | list[str] | None = None
    original_text: str | None = None
    conditions: list[str] = Field(default_factory=list)
    exceptions: list[str] = Field(default_factory=list)


# ── ODP 1: Criminalization (Ch. III, Art. 15-25) ─────────────

class CriminalizationPattern(BaseModel):
    """Offence-defining provisions. Maps the classical elements of a
    criminal norm: who did what, to whom, how, with what intent, etc.

    Used by UNCAC Art. 15-25 and corresponding national law sections
    (e.g. Bribery Act s.1, s.2, s.6, s.7).

    Sanctions are NOT here — they live on the Provision level as
    SanctionDetail, which is more structured for national laws.
    """
    perpetrator: ConceptSlot = Field(default_factory=ConceptSlot)
    conduct: ConceptSlot = Field(default_factory=ConceptSlot)
    recipient: ConceptSlot = Field(default_factory=ConceptSlot)
    advantage: ConceptSlot = Field(default_factory=ConceptSlot)
    mens_rea: ConceptSlot = Field(default_factory=ConceptSlot)
    mode: ConceptSlot = Field(default_factory=ConceptSlot)
    purpose: ConceptSlot = Field(default_factory=ConceptSlot)
    beneficiary: ConceptSlot = Field(default_factory=ConceptSlot)


# ── ODP 2: Institutional (Ch. II, Art. 5-14, 36) ─────────────

class InstitutionalPattern(BaseModel):
    """Provisions requiring the existence of bodies, systems, or
    organizational structures.

    Used by UNCAC Art. 6 (anti-corruption body), Art. 9 (procurement),
    Art. 36 (specialized authorities), etc.
    """
    institution: ConceptSlot = Field(default_factory=ConceptSlot)
    mandate: ConceptSlot = Field(default_factory=ConceptSlot)
    independence: ConceptSlot = Field(default_factory=ConceptSlot)
    resources: ConceptSlot = Field(default_factory=ConceptSlot)
    powers: ConceptSlot = Field(default_factory=ConceptSlot)
    reporting: ConceptSlot = Field(default_factory=ConceptSlot)
    accountability: ConceptSlot = Field(default_factory=ConceptSlot)


# ── ODP 3: Protection (Ch. III, Art. 32-33) ──────────────────

class ProtectionPattern(BaseModel):
    """Provisions requiring protection mechanisms for persons who
    participate in anti-corruption efforts.

    Used by UNCAC Art. 32 (witnesses/experts/victims),
    Art. 33 (reporting persons / whistleblowers).
    """
    protected_person: ConceptSlot = Field(default_factory=ConceptSlot)
    protected_action: ConceptSlot = Field(default_factory=ConceptSlot)
    prohibited_retaliation: ConceptSlot = Field(default_factory=ConceptSlot)
    remedy: ConceptSlot = Field(default_factory=ConceptSlot)
    qualifying_conditions: ConceptSlot = Field(default_factory=ConceptSlot)


# ── ODP 4: Cooperation (Ch. IV, Art. 43-50) ──────────────────

class CooperationPattern(BaseModel):
    """Provisions governing cross-border legal cooperation.

    Used by UNCAC Art. 44 (extradition), Art. 46 (mutual legal
    assistance), Art. 48 (law enforcement cooperation), etc.
    """
    mechanism: ConceptSlot = Field(default_factory=ConceptSlot)
    requesting_state: ConceptSlot = Field(default_factory=ConceptSlot)
    requested_state: ConceptSlot = Field(default_factory=ConceptSlot)
    preconditions: ConceptSlot = Field(default_factory=ConceptSlot)
    grounds_for_refusal: ConceptSlot = Field(default_factory=ConceptSlot)
    procedures: ConceptSlot = Field(default_factory=ConceptSlot)


# ── ODP 5: Asset Recovery (Ch. V, Art. 51-59) ────────────────

class AssetRecoveryPattern(BaseModel):
    """Provisions governing the tracing, freezing, confiscation
    and return of corruption proceeds.

    Used by UNCAC Art. 52 (prevention of transfers), Art. 53
    (direct recovery), Art. 54-55 (confiscation), Art. 57 (return).
    """
    asset_type: ConceptSlot = Field(default_factory=ConceptSlot)
    asset_status: ConceptSlot = Field(default_factory=ConceptSlot)
    mechanism: ConceptSlot = Field(default_factory=ConceptSlot)
    preconditions: ConceptSlot = Field(default_factory=ConceptSlot)
    procedures: ConceptSlot = Field(default_factory=ConceptSlot)
    return_conditions: ConceptSlot = Field(default_factory=ConceptSlot)


# ── Union of all patterns ─────────────────────────────────────

AnyPattern = Annotated[
    Union[
        CriminalizationPattern,
        InstitutionalPattern,
        ProtectionPattern,
        CooperationPattern,
        AssetRecoveryPattern,
    ],
    Field(discriminator=None),
]


# ── Shared cross-cutting concepts ────────────────────────────

class JurisdictionScope(BaseModel):
    """How broadly a provision applies geographically."""
    territorial: bool = False
    nationality_based: bool = False
    extraterritorial: bool = False
    universal: bool = False
    details: str | None = None


class SanctionDetail(BaseModel):
    """Penalties or consequences attached to a provision.

    For UNCAC: qualitative requirements go in `details`
    (e.g. "effective, proportionate and dissuasive").
    For national law: structured fields get filled too
    (e.g. imprisonment_max="10 years", fine_max="unlimited").
    """
    criminal: bool = False
    civil: bool = False
    administrative: bool = False
    imprisonment_max: str | None = None
    fine_max: str | None = None
    other: list[str] = Field(default_factory=list)
    details: str | None = None


class DefinedTerm(BaseModel):
    """A term formally defined in the document."""
    term: str
    definition_text: str
    source_provision: str


# ── Provision: ties metadata + pattern together ──────────────

class Provision(BaseModel):
    """A single article (UNCAC) or section (national law) with its
    ontological content.

    The pattern field holds the domain-specific concepts. Which pattern
    to use is determined by pattern_type. Empty slots in the pattern
    mean the provision doesn't specify that aspect.

    Sub-provisions (e.g. Art. 15(a), Art. 15(b)) share a parent_id
    so they can be grouped and inherit shared context like the
    deontic framing.
    """
    id: str                         # "UNCAC/ART_15_A" or "UKBA/S1"
    parent_id: str | None = None    # "UNCAC/ART_15" if this is a sub-provision
    document: str                   # "UNCAC" or "UK_BRIBERY_ACT_2010"
    number: str                     # "15" or "1"
    paragraph: str | None = None    # "a", "b", "1", "2", etc.
    title: str
    full_text: str
    deontic_strength: DeonticStrength
    normative_force: NormativeForce
    pattern_type: PatternType
    pattern: AnyPattern
    jurisdiction: JurisdictionScope | None = None
    sanctions: SanctionDetail | None = None
    defined_terms: list[DefinedTerm] = Field(default_factory=list)
    cross_references: list[str] = Field(default_factory=list)
    notes: str | None = None


# ── Document: collection of provisions ────────────────────────

class StructuredLegalDocument(BaseModel):
    """A fully structured legal document — either an international
    standard (UNCAC) or a national law (Bribery Act).

    This replaces the old StructuredDocument model.
    """
    doc_id: str
    title: str
    doc_type: str                   # "international_standard" or "national_law"
    jurisdiction: str               # "international" or "UK"
    provisions: list[Provision] = Field(default_factory=list)
    defined_terms: list[DefinedTerm] = Field(default_factory=list)