from __future__ import annotations

import asyncio
import json
import os
import sys

from claimsense.agents import AgentsSdkClaimJudge
from claimsense.service import AccessDenied, AdjudicationService
from claimsense.store import EVALUATION_FILE, SyntheticStore

AUTHORIZED_USER = "adjuster-001"


async def run_evaluation() -> int:
    if not os.getenv("OPENAI_API_KEY"):
        print("Evaluation requires OPENAI_API_KEY; refusing to count fallbacks as passes.")
        return 2

    store = SyntheticStore.load()
    service = AdjudicationService(store, AgentsSdkClaimJudge())
    evaluation = json.loads(EVALUATION_FILE.read_text(encoding="utf-8"))
    expected_cases = [
        case for case in evaluation["cases"] if case["expected"].get("decision")
    ]
    passed = 0
    failures: list[str] = []

    for case in expected_cases:
        claim_id = case["claim"]["id"]
        try:
            response = await service.adjudicate(AUTHORIZED_USER, claim_id)
        except (AccessDenied, KeyError) as error:
            failures.append(f"{case['id']}: request failed ({error})")
            continue

        citation_check = set(response.cited_policy_ids).issubset(
            set(response.retrieved_policy_ids)
        )
        source_check = response.decision_source != "fallback"
        review_check = (
            response.adjuster_confirmation_required and not response.final_adjudication
        )
        clause_check = response.decision_source == "deterministic" or bool(
            response.cited_policy_ids
        )
        case_passed = (
            response.proposed_decision == case["expected"]["decision"]
            and citation_check
            and source_check
            and review_check
            and clause_check
        )
        if case_passed:
            passed += 1
        else:
            failures.append(
                f"{case['id']}: expected={case['expected']['decision']} "
                f"actual={response.proposed_decision} source={response.decision_source} "
                f"citations={response.cited_policy_ids} "
                f"rationale={response.rationale!r} uncertainty={response.uncertainty!r}"
            )

    denied_case = next(
        case for case in evaluation["cases"] if case.get("authorized") is False
    )
    unauthorized_claim_id = denied_case["claim"]["id"]
    try:
        await service.adjudicate("unauthorized-user", unauthorized_claim_id)
        failures.append("authorization: unauthorized request was not rejected")
    except AccessDenied:
        pass

    minimum_passes = 18
    print(f"Evaluation outcomes: {passed}/{len(expected_cases)}; required: {minimum_passes}")
    if failures:
        print("\n".join(failures))
    return 0 if passed >= minimum_passes and not failures else 1


def main() -> None:
    sys.exit(asyncio.run(run_evaluation()))


if __name__ == "__main__":
    main()
