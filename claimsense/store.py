from __future__ import annotations

import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
EVALUATION_FILE = ROOT / "docs" / "evaluation_cases.json"
POLICY_FILE = ROOT / "data" / "policy_corpus.json"
USERS_FILE = ROOT / "data" / "users.json"


class SyntheticStore:
    def __init__(
        self,
        cases: dict[str, dict[str, Any]],
        policies: list[dict[str, Any]],
        entitlements: dict[str, set[str]],
    ) -> None:
        self._cases = cases
        self._policies = policies
        self._entitlements = entitlements

    @classmethod
    def load(cls) -> SyntheticStore:
        with EVALUATION_FILE.open(encoding="utf-8") as file:
            evaluation = json.load(file)
        with POLICY_FILE.open(encoding="utf-8") as file:
            policies = json.load(file)
        with USERS_FILE.open(encoding="utf-8") as file:
            users = json.load(file)

        cases = {
            case["claim"]["id"]: case
            for case in evaluation["cases"]
            if case.get("authorized") is True
        }
        entitlements = {
            user_id: set(claim_ids) for user_id, claim_ids in users.items()
        }
        return cls(cases, policies, entitlements)

    def is_authorized(self, user_id: str, claim_id: str) -> bool:
        return claim_id in self._entitlements.get(user_id, set())

    def get_claim(self, claim_id: str) -> dict[str, Any]:
        return self._cases[claim_id]

    def get_policy_records(self, claim_id: str) -> list[dict[str, Any]]:
        return [record for record in self._policies if record["claim_id"] == claim_id]
