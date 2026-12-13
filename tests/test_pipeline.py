from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from claimsense.agents import AgentUnavailable
from claimsense.models import EvidenceAssessment, ModelJudgment
from claimsense.policy import retrieve_policy
from claimsense.service import AccessDenied, AdjudicationService
from claimsense.store import SyntheticStore
from claimsense.main import app


class SpyJudge:
    def __init__(self, *, failure: bool = False, decision: str = "approve") -> None:
        self.calls = 0
        self.failure = failure
        self.decision = decision

    async def judge(
        self, claim: dict[str, Any], retrieved_records: list[dict[str, Any]]
    ) -> tuple[EvidenceAssessment, ModelJudgment]:
        self.calls += 1
        assert claim["claim"]["id"]
        if self.failure:
            raise AgentUnavailable("test model outage")
        clause = next(
            record
            for record in retrieved_records
            if record["kind"] in {"policy_clause", "policy_endorsement"}
        )
        return (
            EvidenceAssessment(
                relevant_policy_ids=[clause["id"]],
                material_issues=[],
                uncertainty=None,
            ),
            ModelJudgment(
                decision=self.decision,
                rationale="Synthetic evidence supports this proposed outcome.",
                cited_policy_ids=[clause["id"]],
                uncertainty=None,
            ),
        )


@pytest.fixture
def store() -> SyntheticStore:
    return SyntheticStore.load()


@pytest.mark.asyncio
async def test_authorization_precedes_agent_and_reveals_no_claim(store: SyntheticStore) -> None:
    judge = SpyJudge()
    service = AdjudicationService(store, judge)

    with pytest.raises(AccessDenied, match="Claim access denied"):
        await service.adjudicate("unauthorized-user", "SYN-CLM-019")

    assert judge.calls == 0


@pytest.mark.asyncio
async def test_model_decision_cites_only_retrieved_clause(store: SyntheticStore) -> None:
    judge = SpyJudge()
    response = await AdjudicationService(store, judge).adjudicate(
        "adjuster-001", "SYN-CLM-001"
    )

    assert response.decision_source == "model"
    assert response.cited_policy_ids
    assert set(response.cited_policy_ids) <= set(response.retrieved_policy_ids)
    assert response.adjuster_confirmation_required
    assert not response.final_adjudication


@pytest.mark.asyncio
async def test_mixed_policy_citations_keep_clause_ids_and_drop_declarations(
    store: SyntheticStore,
) -> None:
    class MixedCitationJudge(SpyJudge):
        async def judge(
            self, claim: dict[str, Any], retrieved_records: list[dict[str, Any]]
        ) -> tuple[EvidenceAssessment, ModelJudgment]:
            assert claim["claim"]["id"] == "SYN-CLM-001"
            clause = next(
                record
                for record in retrieved_records
                if record["kind"] == "policy_clause"
            )
            declaration = next(
                record
                for record in retrieved_records
                if record["kind"] == "policy_declarations"
            )
            cited_ids = [declaration["id"], clause["id"]]
            return (
                EvidenceAssessment(
                    relevant_policy_ids=cited_ids,
                    material_issues=[],
                    uncertainty=None,
                ),
                ModelJudgment(
                    decision="approve",
                    rationale="The retrieved clause supports this proposed outcome.",
                    cited_policy_ids=cited_ids,
                    uncertainty=None,
                ),
            )

    response = await AdjudicationService(store, MixedCitationJudge()).adjudicate(
        "adjuster-001", "SYN-CLM-001"
    )

    assert response.decision_source == "model"
    assert response.cited_policy_ids == ["POL-001-COL"]
    assert set(response.cited_policy_ids) <= set(response.retrieved_policy_ids)


@pytest.mark.asyncio
async def test_out_of_period_result_is_deterministic_without_agent_call(
    store: SyntheticStore,
) -> None:
    judge = SpyJudge()
    response = await AdjudicationService(store, judge).adjudicate(
        "adjuster-001", "SYN-CLM-013"
    )

    assert response.proposed_decision == "deny"
    assert response.decision_source == "deterministic"
    assert response.cited_policy_ids == ["POL-013-DEC"]
    assert judge.calls == 0


@pytest.mark.asyncio
async def test_agent_failure_is_an_explicit_routed_fallback(store: SyntheticStore) -> None:
    response = await AdjudicationService(store, SpyJudge(failure=True)).adjudicate(
        "adjuster-001", "SYN-CLM-001"
    )

    assert response.proposed_decision == "route"
    assert response.decision_source == "fallback"
    assert response.fallback_reason == "test model outage"
    assert response.cited_policy_ids == []


@pytest.mark.asyncio
async def test_agent_cannot_cite_policy_not_selected_or_retrieved(
    store: SyntheticStore,
) -> None:
    class InvalidJudge(SpyJudge):
        async def judge(
            self, claim: dict[str, Any], retrieved_records: list[dict[str, Any]]
        ) -> tuple[EvidenceAssessment, ModelJudgment]:
            assert claim["claim"]["id"] == "SYN-CLM-001"
            assert "POL-999-FAKE" not in {
                record["id"] for record in retrieved_records
            }
            return (
                EvidenceAssessment(
                    relevant_policy_ids=["POL-999-FAKE"],
                    material_issues=[],
                    uncertainty=None,
                ),
                ModelJudgment(
                    decision="approve",
                    rationale="This would be an unsupported policy citation.",
                    cited_policy_ids=["POL-999-FAKE"],
                    uncertainty=None,
                ),
            )

    response = await AdjudicationService(store, InvalidJudge()).adjudicate(
        "adjuster-001", "SYN-CLM-001"
    )

    assert response.decision_source == "fallback"
    assert response.proposed_decision == "route"


@pytest.mark.asyncio
async def test_unresolved_uncertainty_cannot_be_returned_as_approve(
    store: SyntheticStore,
) -> None:
    class UncertainJudge(SpyJudge):
        async def judge(
            self, claim: dict[str, Any], retrieved_records: list[dict[str, Any]]
        ) -> tuple[EvidenceAssessment, ModelJudgment]:
            result = await super().judge(claim, retrieved_records)
            assessment, judgment = result
            assessment.uncertainty = "The claim accounts materially conflict."
            return assessment, judgment

    response = await AdjudicationService(store, UncertainJudge()).adjudicate(
        "adjuster-001", "SYN-CLM-001"
    )

    assert response.proposed_decision == "route"
    assert response.decision_source == "fallback"


@pytest.mark.parametrize("decision", ["approve", "flag", "route", "deny"])
@pytest.mark.asyncio
async def test_model_can_produce_each_supported_outcome(
    store: SyntheticStore, decision: str
) -> None:
    response = await AdjudicationService(
        store, SpyJudge(decision=decision)
    ).adjudicate("adjuster-001", "SYN-CLM-001")

    assert response.proposed_decision == decision
    assert response.decision_source == "model"


def test_policy_retrieval_never_returns_another_claims_records(
    store: SyntheticStore,
) -> None:
    claim = store.get_claim("SYN-CLM-001")
    candidates = store.get_policy_records("SYN-CLM-001") + store.get_policy_records(
        "SYN-CLM-002"
    )

    retrieved = retrieve_policy(claim, candidates)

    assert retrieved
    assert {record["claim_id"] for record in retrieved} == {"SYN-CLM-001"}


def test_api_authentication_and_denial_responses_expose_no_claim_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CLAIMSENSE_ADJUSTER_TOKEN", "test-token")
    client = TestClient(app)

    unauthenticated = client.post("/claims/SYN-CLM-019/adjudicate")
    unauthorized = client.post(
        "/claims/SYN-CLM-019/adjudicate",
        headers={"Authorization": "Bearer test-token"},
    )

    assert unauthenticated.status_code == 401
    assert unauthorized.status_code == 403
    assert "SYN-CLM-019" not in unauthenticated.text
    assert "SYN-CLM-019" not in unauthorized.text
