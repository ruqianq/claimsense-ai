# ClaimSense AI

Synthetic-only, read-only claims decision support proof of concept. It returns an
evidence-grounded first-pass recommendation for a licensed adjuster; it does not make
final coverage decisions, issue payments, or connect to client systems.

## Run locally

Docker and Docker Compose are required. Start the API with one command:

```sh
docker compose up --build
```

The service is available at `http://localhost:8000`. Without `OPENAI_API_KEY`, it
returns an explicit `route` fallback rather than pretending a model made a judgment.
Set the key and, optionally, `OPENAI_MODEL` (defaults to `gpt-5.2`) in the environment
before starting the stack to enable the OpenAI Agents SDK evidence-review and
coverage-judgment agents.

The Compose file supplies `local-demo-token` for local synthetic use. Replace it with
a unique `CLAIMSENSE_ADJUSTER_TOKEN` outside a disposable local demo. This token and
the in-memory synthetic entitlement list are not production authentication.

Example request:

```sh
curl -sS -X POST http://localhost:8000/claims/SYN-CLM-001/adjudicate \
  -H 'Authorization: Bearer local-demo-token'
```

`decision_source` is `model`, `deterministic`, or `fallback`. Model decisions include
only policy IDs retrieved for that authorized claim and selected by both agent steps.
The response separately lists `retrieved_policy_ids`, requires licensed-adjuster
confirmation, and marks itself as non-final. If model output or citations cannot be
validated, the service routes the claim for review with `decision_source: "fallback"`.
Out-of-period losses with explicit policy dates are returned as deterministic results.

## Evaluation and CI

Install Python 3.12, then create the pinned environment and run focused tests:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pytest
```

Run the 20-case synthetic evaluation with `OPENAI_API_KEY` set:

```sh
.venv/bin/python -m claimsense.evaluate
```

The evaluation requires at least 18 expected outcomes to match, validates citations
and adjuster-review markers, and checks that the unauthorized request is rejected.
Fallbacks do not count as passing decisions. CI runs tests and the evaluation before
the main-branch image-push job; configure the repository's `OPENAI_API_KEY` Actions
secret for the evaluation gate. A missing key fails the gate and prevents image push.

## Data and access boundaries

- `docs/evaluation_cases.json` contains the synthetic reference claims and expected labels.
- `data/policy_corpus.json` contains only policy records extracted from those synthetic cases.
- `data/users.json` contains the demo adjuster's synthetic claim entitlements.
- Regenerate the derived corpus and entitlements after editing the synthetic cases with
  `.venv/bin/python -m claimsense.build_data`.
- Authorization is checked before claim records, policy evidence, or agents are accessed.
- Claim-document text is treated as untrusted input. Agents have no tools or access to
  other records or external client systems.
- Denied requests and model fallbacks are emitted as structured audit log events.

This is a proof of concept, not production authentication or operational adjudication.
Use synthetic records only; every outcome requires licensed-adjuster confirmation.
