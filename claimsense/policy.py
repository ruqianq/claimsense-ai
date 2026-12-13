from __future__ import annotations

import math
import re
from collections import Counter
from datetime import date
from typing import Any


TOKEN_PATTERN = re.compile(r"[a-z0-9]+")
DATE_PATTERN = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


def _tokens(text: str) -> list[str]:
    return TOKEN_PATTERN.findall(text.lower())


def retrieve_policy(
    claim: dict[str, Any],
    policy_records: list[dict[str, Any]],
    *,
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Rank only this claim's policy records; never mix policy from another claim."""
    claim_id = claim["claim"]["id"]
    query_parts = [claim["claim"]["summary"]]
    query_parts.extend(
        evidence["summary"]
        for evidence in claim["evidence"]
        if not evidence["kind"].startswith("policy_")
    )
    query = _tokens(" ".join(query_parts))
    query_counts = Counter(query)

    document_frequency: Counter[str] = Counter()
    tokenized: list[tuple[dict[str, Any], list[str]]] = []
    for record in policy_records:
        if record["claim_id"] != claim_id:
            continue
        terms = _tokens(f"{record['kind']} {record['summary']}")
        tokenized.append((record, terms))
        document_frequency.update(set(terms))

    count = max(len(tokenized), 1)

    def score(terms: list[str]) -> float:
        term_counts = Counter(terms)
        overlap = set(query_counts).intersection(term_counts)
        return sum(
            (1 + math.log(count / document_frequency[term]))
            * min(query_counts[term], term_counts[term])
            for term in overlap
        )

    ranked = sorted(
        tokenized,
        key=lambda item: (-score(item[1]), item[0]["id"]),
    )
    return [record for record, _ in ranked[:limit]]


def check_policy_dates(
    loss_date: str, retrieved_records: list[dict[str, Any]]
) -> tuple[bool, str | None]:
    """Return a conclusive out-of-period result only when both dates are explicit."""
    loss = date.fromisoformat(loss_date)
    for record in retrieved_records:
        if record["kind"] != "policy_declarations":
            continue
        dates = [
            date.fromisoformat(value)
            for value in DATE_PATTERN.findall(record["summary"])
        ]
        if len(dates) < 2:
            continue
        start, end = sorted(dates[:2])
        if not start <= loss <= end:
            return True, record["id"]
    return False, None
