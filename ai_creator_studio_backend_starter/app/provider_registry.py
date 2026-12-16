"""Versioned, evidence-backed Provider/Model/Capability registry (PoC static registry).

Registry entries are deliberately conservative. FASHN is documented but has not
passed a live/sandbox contract test in this repository, so production dispatch is
blocked. Mock is available only for flow tests and never represents image output.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Any

REGISTRY_VERSION = "2026-11-02.1"

@dataclass(frozen=True)
class CapabilityRecord:
    provider_id: str
    model_id: str
    capability_key: str
    input_schema_version: str
    output_schema_version: str
    verification_status: str
    status: str
    supports_async: bool
    supports_status_query: bool
    supports_cancel: bool
    supports_webhook: bool
    idempotency_support: str
    production_eligible: bool
    evidence_ref: tuple[str, ...]
    notes: str

_RECORDS = (
    CapabilityRecord("mock", "mock-tryon", "TRY_ON_IMAGE", "try-on.v1", "image-manifest.v1",
        "CONTRACT_TESTED", "ACTIVE", True, True, False, False, "NONE", False,
        ("repository:tests/test_api.py",), "Flow-only adapter; no image generation."),
    CapabilityRecord("fashn", "tryon-v1.6", "TRY_ON_IMAGE", "try-on.v1", "image-manifest.v1",
        "DOCUMENTED", "PENDING_CONTRACT_TEST", True, True, False, True, "NOT_DOCUMENTED", False,
        ("https://docs.fashn.ai/api-overview/api-fundamentals",),
        "Official API docs reviewed; live/sandbox contract, rights and usage evidence pending."),
    CapabilityRecord("fashn", "tryon-max", "TRY_ON_IMAGE", "try-on.v1", "image-manifest.v1",
        "DOCUMENTED", "PENDING_CONTRACT_TEST", True, True, False, True, "NOT_DOCUMENTED", False,
        ("https://docs.fashn.ai/api-overview/api-fundamentals",),
        "Official API docs reviewed; live/sandbox contract, rights and usage evidence pending."),
    # Local PC engine (tools/local_vton_service.py): self-hosted FASHN VTON v1.5 (Apache-2.0 code) for the local demo. No paid call, no third party, but NEVER production eligible:
    # the rights review of the human-parser weights and of the model's training data is open, and it runs on one operator PC.
    CapabilityRecord("local_vton", "fashn-vton-1.5", "TRY_ON_IMAGE", "try-on.v1", "image-manifest.v1",
        "LOCAL_ONLY", "ACTIVE", True, True, False, False, "NONE", False,
        ("repository:tests/test_local_vton_provider.py", "https://github.com/fashn-AI/fashn-vton-1.5"),
        "Self-hosted FASHN VTON v1.5 on the operator's own PC; demo / PoC only. Library pictures only, no garment edits, tops/bottoms/one-pieces."),
    # R-ENGINE-01 (reply 65): the in-house 3D fitting engine as a CLOSED SLOT. Nothing dispatches to it: no adapter exists, it is never production eligible, and its data handling is
    # deliberately left UNRECORDED (see data_policy) until a hosting decision exists. Evidence is the track-A work in the repository (app/garment_fit.py), not a live contract test.
    CapabilityRecord("own3d", "fitted-shell-v0", "TRY_ON_IMAGE", "try-on.v1", "image-manifest.v1",
        "RESEARCH_ONLY", "NOT_INTEGRATED", False, False, False, False, "NONE", False,
        ("repository:app/garment_fit.py", "repository:tests/test_garment_fit.py"),
        "Closed slot for the in-house 3D engine: a stiff garment shell on a measurement mannequin (no cloth simulation, not photo-real). No adapter, no hosting decision, no live call."),
    # Lane 5: photo -> 3D candidates from the public research of R-075 (2026-11-17). RESEARCH_ONLY: nothing here is integrated, called, signed up for or priced reliably.
    CapabilityRecord("mock3d", "mock-image-to-3d", "IMAGE_TO_3D", "image-to-3d.v1", "glb.v1",
        "CONTRACT_TESTED", "ACTIVE", False, False, False, False, "NONE", False,
        ("repository:tests/test_image_to_3d_slot.py",), "Flow-only adapter: returns a tiny valid .glb that records the source picture hash; no reconstruction."),
    CapabilityRecord("meshy", "image-to-3d", "IMAGE_TO_3D", "image-to-3d.v1", "glb.v1",
        "RESEARCH_ONLY", "NOT_INTEGRATED", True, True, False, False, "NOT_DOCUMENTED", False,
        ("https://docs.meshy.ai/api/pricing",), "Public pricing page only; credits per call (sources disagree on USD); API contract, rights and data handling NOT reviewed."),
    CapabilityRecord("tripo", "image-to-3d", "IMAGE_TO_3D", "image-to-3d.v1", "glb.v1",
        "RESEARCH_ONLY", "NOT_INTEGRATED", True, True, False, False, "NOT_DOCUMENTED", False,
        ("https://www.3daistudio.com/blog/best-3d-model-generation-apis-2026",), "Third-party comparison only; per-call price sources disagree (USD 0.20-2.00); NOT reviewed."),
    CapabilityRecord("stability", "sf3d", "IMAGE_TO_3D", "image-to-3d.v1", "glb.v1",
        "RESEARCH_ONLY", "NOT_INTEGRATED", True, True, False, False, "NOT_DOCUMENTED", False,
        ("https://apidog.com/blog/best-image-to-3d-api",), "Third-party comparison only (about USD 0.10 / 0.04 per call); open-weights hosting not assessed; NOT reviewed."),
)

# What each provider does with the photos we send (R-037 / reply 14). Taken from the provider's public documentation read on 2026-11-15 and NOT
# verified by a live call or by a signed agreement: every entry must keep "terms_check_required" until the provider's terms are reviewed.
PROVIDER_DATA_POLICY = {
    "fashn": {
        "trains_on_customer_content": False,          # documentation: customer content is not used for training unless opted in by separate agreement
        "input_retention": "base64 input is deleted after processing (within a day); URL inputs leave only the URL in the request log",
        "output_retention": "CDN output is deleted after 3 days (return_base64 output expires after 60 minutes): copy the result at once",
        "request_log_deletion": "request records are not deleted automatically and there is no deletion API: ask the provider by e-mail",
        "source": "https://docs.fashn.ai/ (read 2026-11-15)",
        "terms_check_required": True,
    },
    "local_vton": {
        "trains_on_customer_content": False,          # runs on the operator's own PC; nothing is sent to a third party
        "input_retention": "pictures are held in the engine process memory only (last 50 jobs); nothing is written by the engine",
        "output_retention": "the picture is copied into the private output store; the engine keeps it in memory until restart",
        "request_log_deletion": "restart the engine process",
        "source": "repository:tools/local_vton_service.py",
        "terms_check_required": True,                 # human-parser weights and training-data rights still to be reviewed
    },
}


def data_policy(provider_id: str) -> dict[str, Any]:
    """The provider's data handling facts, or an explicit 'unknown' record (never an empty answer that could read as 'safe')."""
    found = PROVIDER_DATA_POLICY.get(str(provider_id).lower())
    return dict(found) if found else {"trains_on_customer_content": None, "terms_check_required": True,
                                      "note": "No data-handling facts recorded for this provider: do not enable it before they are."}


def list_capabilities() -> list[dict[str, Any]]:
    return [{**asdict(item), "evidence_ref": list(item.evidence_ref)} for item in _RECORDS]

def find_capability(provider_id: str, model_id: str, capability_key: str = "TRY_ON_IMAGE") -> CapabilityRecord | None:
    return next((r for r in _RECORDS if r.provider_id == provider_id and r.model_id == model_id
                 and r.capability_key == capability_key), None)

class ProviderPolicyError(ValueError):
    def __init__(self, code: str, message: str, status_code: int = 503):
        super().__init__(message); self.code = code; self.status_code = status_code

def resolve_manual(provider_id: str, model_id: str, *, purpose: str = "production") -> CapabilityRecord:
    record = find_capability(provider_id, model_id)
    if record is None:
        raise ProviderPolicyError("UNSUPPORTED_CAPABILITY", "Selected provider/model does not support TRY_ON_IMAGE.", 422)
    if record.status == "SUSPENDED":
        raise ProviderPolicyError("PROVIDER_SUSPENDED", "Selected provider/model is suspended.")
    if record.verification_status in {"UNVERIFIED", "SUSPENDED"}:
        raise ProviderPolicyError("CAPABILITY_NOT_VERIFIED", "Selected capability is not verified.")
    if purpose == "production" and not record.production_eligible:
        raise ProviderPolicyError("PROVIDER_NOT_PRODUCTION_READY",
            "Selected provider/model has not completed the required contract, rights and live verification gates.")
    return record

def resolve_routing(mode: str, provider_id: str, model_id: str) -> CapabilityRecord:
    mode = mode.upper()
    if mode == "AUTO":
        # AUTO scoring/fallback weights are explicitly awaiting PO approval.
        raise ProviderPolicyError("AUTO_ROUTING_NOT_APPROVED", "AUTO routing is disabled until its policy and fallback rules are approved.", 409)
    if mode != "MANUAL":
        raise ProviderPolicyError("INVALID_ROUTING_MODE", "Routing mode must be MANUAL or AUTO.", 422)
    return resolve_manual(provider_id, model_id, purpose="production")
