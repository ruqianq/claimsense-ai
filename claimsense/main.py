from __future__ import annotations

import hmac
import json
import logging
import os

from fastapi import FastAPI, Header, HTTPException

from claimsense.models import DecisionResponse
from claimsense.service import AccessDenied, create_service

logger = logging.getLogger("claimsense.audit")

app = FastAPI(
    title="ClaimSense synthetic adjudication POC",
    description="Read-only evidence-cited recommendations for synthetic claims.",
    version="0.1.0",
)
service = create_service()


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/claims/{claim_id}/adjudicate", response_model=DecisionResponse)
async def adjudicate(
    claim_id: str, authorization: str | None = Header(default=None)
) -> DecisionResponse:
    expected_token = os.getenv("CLAIMSENSE_ADJUSTER_TOKEN")
    supplied_token = (
        authorization.removeprefix("Bearer ").strip()
        if authorization and authorization.startswith("Bearer ")
        else ""
    )
    if not expected_token or not hmac.compare_digest(supplied_token, expected_token):
        logger.warning(
            json.dumps(
                {
                    "event": "authentication_denied",
                    "user_id": "anonymous",
                    "requested_claim_id": claim_id,
                }
            )
        )
        raise HTTPException(status_code=401, detail="Authentication required")
    try:
        return await service.adjudicate("adjuster-001", claim_id)
    except AccessDenied as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
