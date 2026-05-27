"""Models for comparing UNCAC provisions against national law.

The comparison works slot-by-slot within aligned provisions:
- Both filled → compare scope (match, broader, narrower, different)
- Only UNCAC filled → GAP in national law
- Only national filled → national elaboration (not a gap)
- Neither filled → not applicable

Conditions and exceptions on slots affect the effective scope:
a slot with value="liable" + exception="adequate procedures defence"
has a narrower effective scope than value="liable" with no exceptions.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class ComparisonResult(str, Enum):
    """Outcome of comparing a single concept slot."""
    MATCH = "match"                        # same scope
    NATIONAL_BROADER = "national_broader"  # national law covers more
    NATIONAL_NARROWER = "national_narrower"  # national law covers less
    DIFFERENT = "different"                # both filled but structurally different
    GAP = "gap"                            # UNCAC requires, national law missing
    NATIONAL_ELABORATION = "elaboration"   # national law adds detail where UNCAC is silent
    NOT_APPLICABLE = "not_applicable"      # neither side specifies


class SlotComparison(BaseModel):
    """Comparison of a single concept slot between UNCAC and national law.

    Example:
        slot_name: "recipient"
        uncac_value: "public official"
        national_value: "another person"
        result: NATIONAL_BROADER
        reasoning: "Bribery Act s.1 applies to any person, not just
                    public officials — broader than UNCAC requirement"
    """
    slot_name: str
    uncac_value: str | list[str] | None = None
    uncac_conditions: list[str] = Field(default_factory=list)
    uncac_exceptions: list[str] = Field(default_factory=list)
    national_value: str | list[str] | None = None
    national_conditions: list[str] = Field(default_factory=list)
    national_exceptions: list[str] = Field(default_factory=list)
    result: ComparisonResult
    reasoning: str | None = None


class ProvisionMapping(BaseModel):
    """Maps one UNCAC provision to one or more national law provisions.

    One UNCAC article can be implemented by multiple national sections
    (e.g. UNCAC Art. 15 → Bribery Act s.1 + s.2).
    One national section can implement multiple UNCAC articles
    (e.g. Bribery Act s.1 covers aspects of Art. 15 and Art. 21).
    """
    uncac_provision_id: str                # "UNCAC/ART_15_A"
    national_provision_ids: list[str]      # ["UKBA/S1"]
    mapping_notes: str | None = None


class ProvisionComparison(BaseModel):
    """Full comparison of one UNCAC provision against its national
    law counterpart(s).

    Contains the mapping (which provisions align) and the slot-by-slot
    comparison results.
    """
    mapping: ProvisionMapping
    uncac_title: str
    uncac_deontic: str                     # "mandatory", "recommended", "optional"
    pattern_type: str                      # "criminalization", "institutional", etc.
    slot_comparisons: list[SlotComparison] = Field(default_factory=list)

    @property
    def gaps(self) -> list[SlotComparison]:
        """Slots where UNCAC requires something national law doesn't cover."""
        return [s for s in self.slot_comparisons if s.result == ComparisonResult.GAP]

    @property
    def broader(self) -> list[SlotComparison]:
        """Slots where national law exceeds UNCAC requirements."""
        return [s for s in self.slot_comparisons
                if s.result == ComparisonResult.NATIONAL_BROADER]

    @property
    def narrower(self) -> list[SlotComparison]:
        """Slots where national law falls short of UNCAC requirements."""
        return [s for s in self.slot_comparisons
                if s.result == ComparisonResult.NATIONAL_NARROWER]

    @property
    def is_compliant(self) -> bool:
        """True if no gaps and no narrower slots exist."""
        return len(self.gaps) == 0 and len(self.narrower) == 0


class ComplianceReport(BaseModel):
    """Full compliance report comparing one national law against UNCAC.

    Aggregates all provision-level comparisons and provides summary
    statistics.
    """
    uncac_doc_id: str                      # "UNCAC"
    national_doc_id: str                   # "UK_BRIBERY_ACT_2010"
    national_jurisdiction: str             # "UK"
    provision_comparisons: list[ProvisionComparison] = Field(default_factory=list)
    unmapped_uncac: list[str] = Field(default_factory=list)
    unmapped_national: list[str] = Field(default_factory=list)
    notes: str | None = None

    @property
    def total_provisions_compared(self) -> int:
        return len(self.provision_comparisons)

    @property
    def mandatory_provisions(self) -> list[ProvisionComparison]:
        return [p for p in self.provision_comparisons if p.uncac_deontic == "mandatory"]

    @property
    def total_gaps(self) -> int:
        return sum(len(p.gaps) for p in self.provision_comparisons)

    @property
    def total_broader(self) -> int:
        return sum(len(p.broader) for p in self.provision_comparisons)

    @property
    def total_narrower(self) -> int:
        return sum(len(p.narrower) for p in self.provision_comparisons)

    @property
    def compliant_provisions(self) -> list[ProvisionComparison]:
        return [p for p in self.provision_comparisons if p.is_compliant]

    @property
    def non_compliant_provisions(self) -> list[ProvisionComparison]:
        return [p for p in self.provision_comparisons if not p.is_compliant]

    def summary(self) -> dict:
        """Quick overview for display or logging."""
        mandatory = self.mandatory_provisions
        mandatory_compliant = [p for p in mandatory if p.is_compliant]
        return {
            "jurisdiction": self.national_jurisdiction,
            "provisions_compared": self.total_provisions_compared,
            "mandatory_total": len(mandatory),
            "mandatory_compliant": len(mandatory_compliant),
            "total_gaps": self.total_gaps,
            "total_narrower": self.total_narrower,
            "total_broader": self.total_broader,
            "unmapped_uncac_provisions": len(self.unmapped_uncac),
        }