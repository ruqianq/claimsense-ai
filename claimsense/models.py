from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Decision = Literal["approve", "flag", "route", "deny"]
DecisionSource = Literal["deterministic", "model", "fallback"]


class EvidenceAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    relevant_policy_ids: list[str] = Field(
        max_length=8,
        description="Retrieved policy clauses or endorsements relevant to the loss.",
    )
    material_issues: list[str] = Field(
        max_length=8,
        description=(
            "Non-blocking discrepancies explicitly supported by supplied evidence; "
            "absence of an optional estimate or repair amount is not a discrepancy."
        ),
    )
    uncertainty: str | None = Field(
        default=None,
        max_length=1000,
        description=(
            "Blocking evidence explicitly missing or conflicting in the supplied record; "
            "do not infer hypothetical requirements, optional repair documents, or "
            "unreferenced endorsements."
        ),
    )


class ModelJudgment(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    decision: Decision
    rationale: str = Field(min_length=12, max_length=1500)
    cited_policy_ids: list[str] = Field(min_length=1, max_length=8)
    uncertainty: str | None = Field(
        default=None,
        max_length=1000,
        description=(
            "Blocking evidence gap or conflict explicit in the supplied record; optional "
            "repair valuation is not a coverage blocker. Do not speculate about unreferenced "
            "endorsements or documentation."
        ),
    )


class DecisionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    claim_id: str
    proposed_decision: Decision
    rationale: str
    cited_policy_ids: list[str]
    retrieved_policy_ids: list[str]
    uncertainty: str | None
    decision_source: DecisionSource
    adjuster_confirmation_required: Literal[True] = True
    final_adjudication: Literal[False] = False
    fallback_reason: str | None = None
