from __future__ import annotations

import json
import logging
import os
from typing import Any

from claimsense.agents import AgentUnavailable, ClaimJudge
from claimsense.models import DecisionResponse, EvidenceAssessment, ModelJudgment
from claimsense.policy import check_policy_dates, retrieve_policy
from claimsense.store import SyntheticStore

logger = logging.getLogger("claimsense.audit")


class AccessDenied(Exception):
    pass


class InvalidAgentJudgment(Exception):
    pass


class AdjudicationService:
    def __init__(self, store: SyntheticStore, judge: ClaimJudge | None) -> None:
        self._store = store
        self._judge = judge

    async def adjudicate(self, user_id: str, claim_id: str) -> DecisionResponse:
        if not self._store.is_authorized(user_id, claim_id):
            logger.warning(
                json.dumps(
                    {
                        "event": "claim_access_denied",
                        "user_id": user_id,
                        "requested_claim_id": claim_id,
                    }
                )
            )
            raise AccessDenied("Claim access denied")

        claim = self._store.get_claim(claim_id)
        records = retrieve_policy(
            claim,
            self._store.get_policy_records(claim_id),
        )
        retrieved_ids = [record["id"] for record in records]
        out_of_period, declaration_id = check_policy_dates(
            claim["claim"]["loss_date"], records
        )
        if out_of_period and declaration_id is not None:
            return DecisionResponse(
                claim_id=claim_id,
                proposed_decision="deny",
                rationale=(
                    "The loss date falls outside the explicit policy effective dates; "
                    "this deterministic check requires licensed-adjuster confirmation."
                ),
                cited_policy_ids=[declaration_id],
                retrieved_policy_ids=retrieved_ids,
                uncertainty=None,
                decision_source="deterministic",
            )

        if self._judge is None:
            return self._fallback(
                claim_id, retrieved_ids, "OPENAI_API_KEY is not configured"
            )

        try:
            assessment, judgment = await self._judge.judge(claim, records)
            cited_policy_ids = self._validate_judgment(assessment, judgment, records)
        except (AgentUnavailable, InvalidAgentJudgment) as error:
            logger.error(
                json.dumps(
                    {
                        "event": "claim_judgment_fallback",
                        "claim_id": claim_id,
                        "reason": str(error),
                    }
                )
            )
            return self._fallback(claim_id, retrieved_ids, str(error))

        return DecisionResponse(
            claim_id=claim_id,
            proposed_decision=judgment.decision,
            rationale=judgment.rationale,
            cited_policy_ids=cited_policy_ids,
            retrieved_policy_ids=retrieved_ids,
            uncertainty=judgment.uncertainty or assessment.uncertainty,
            decision_source="model",
        )

    @staticmethod
    def _validate_judgment(
        assessment: EvidenceAssessment,
        judgment: ModelJudgment,
        retrieved_records: list[dict[str, Any]],
    ) -> list[str]:
        retrieved_ids = {record["id"] for record in retrieved_records}
        clause_ids = {
            record["id"]
            for record in retrieved_records
            if record["kind"] in {"policy_clause", "policy_endorsement"}
        }
        cited_ids = set(judgment.cited_policy_ids)
        if (
            judgment.decision != "route"
            and (assessment.uncertainty or judgment.uncertainty)
        ):
            raise InvalidAgentJudgment(
                "A judgment with unresolved uncertainty must route for review"
            )
        if not assessment.relevant_policy_ids:
            raise InvalidAgentJudgment("Evidence review selected no policy records")
        if not set(assessment.relevant_policy_ids).issubset(retrieved_ids):
            raise InvalidAgentJudgment(
                "Evidence review cited a policy record that was not retrieved"
            )
        if not cited_ids.issubset(set(assessment.relevant_policy_ids)):
            raise InvalidAgentJudgment(
                "Coverage judgment cited a policy record not selected by evidence review"
            )
        clause_citations = list(
            dict.fromkeys(
                policy_id
                for policy_id in judgment.cited_policy_ids
                if policy_id in clause_ids
            )
        )
        if not clause_citations:
            raise InvalidAgentJudgment(
                "Coverage judgment must cite a retrieved policy clause or endorsement"
            )
        return clause_citations

    @staticmethod
    def _fallback(
        claim_id: str, retrieved_ids: list[str], reason: str
    ) -> DecisionResponse:
        return DecisionResponse(
            claim_id=claim_id,
            proposed_decision="route",
            rationale=(
                "No model-generated coverage judgment is available. The claim is routed "
                "for licensed-adjuster review rather than receiving an unsupported decision."
            ),
            cited_policy_ids=[],
            retrieved_policy_ids=retrieved_ids,
            uncertainty="Automated evidence assessment is unavailable; manual review is required.",
            decision_source="fallback",
            fallback_reason=reason,
        )


def create_service(store: SyntheticStore | None = None) -> AdjudicationService:
    from claimsense.agents import AgentsSdkClaimJudge

    configured_store = store or SyntheticStore.load()
    judge = AgentsSdkClaimJudge() if os.getenv("OPENAI_API_KEY") else None
    return AdjudicationService(configured_store, judge)
