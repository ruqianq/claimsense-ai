from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from claimsense.store import EVALUATION_FILE, POLICY_FILE, USERS_FILE


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=True, indent=2) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    with EVALUATION_FILE.open(encoding="utf-8") as file:
        cases = json.load(file)["cases"]

    policies = [
        {
            "claim_id": case["claim"]["id"],
            "id": evidence["id"],
            "kind": evidence["kind"],
            "summary": evidence["summary"],
        }
        for case in cases
        for evidence in case["evidence"]
        if evidence["kind"].startswith("policy_")
    ]
    users = {
        "adjuster-001": [
            case["claim"]["id"] for case in cases if case.get("authorized") is True
        ]
    }
    _write_json(POLICY_FILE, policies)
    _write_json(USERS_FILE, users)


if __name__ == "__main__":
    main()
