"""Self-hosted FASHN VTON v1.5 on the operator's own PC (``tools/local_vton_service.py``), as a try-on provider.

DEMO / PoC ONLY. It is never production eligible (see provider_registry): no paid call and no third party is involved, but the rights review of the
human-parser weights and of the training data is still open. It is switched on with ``PROVIDER_MODE=local_vton`` plus ``LOCAL_VTON_BASE_URL``.

How it differs from FASHN: the engine is on the same PC, so it reads the picked library pictures itself (no public https address is needed, see
``needs_public_input_urls``), and it hands the finished picture back through a reserved pseudo host that ``output_store`` maps to ``LOCAL_VTON_BASE_URL``.
Only pictures picked from "my library" are supported (no free addresses: the server must not fetch arbitrary URLs) and no garment edits.
"""
from __future__ import annotations

import hashlib
import re

import httpx

from app import config
from app.providers.base import ProviderAdapterError

PSEUDO_HOST = "local-vton.invalid"          # reserved name (RFC 2606): never resolves; output_store maps it to LOCAL_VTON_BASE_URL
MAX_INPUT_BYTES = 15 * 1024 * 1024
_ID = re.compile(r"^[0-9a-f]{32}$")
# The engine knows tops / bottoms / one-pieces / outfit plus the accessory categories hat / bag. "outerwear" and the default "auto" are run as "tops" (a limit, not a guess about the garment).
_CATEGORY = {"tops": "tops", "bottoms": "bottoms", "one-pieces": "one-pieces", "outfit": "outfit", "outerwear": "tops", "hat": "hat", "bag": "bag", "auto": "tops"}
# PR #303: optional form fields forwarded to the PC engine's /jobs only when the job payload asks for them (the engine applies fit_hint on tops only).
FIT_HINTS = {"cropped_waist"}
MAX_EXTRA_CHARS = 240


def _read_item(payload: dict, side: str) -> bytes:
    """The bytes of the library item picked for ``side`` ("model" or "garment"): same checks as the signed-address path (workspace, kind, current version, checksum)."""
    from app import tryon_inputs
    from app.assets import store
    _url_key, item_key, kinds = tryon_inputs.SIDES[side]
    workspace_id = payload["workspace_id"]
    try:
        found = tryon_inputs.resolve_item(workspace_id, payload[item_key], kinds)
        record = store.get_asset_version_record(found["asset_id"], workspace_id, found["version_id"])
    except tryon_inputs.TryOnInputError as exc:
        raise ProviderAdapterError("LOCAL_VTON_INPUT_UNAVAILABLE", f"The {side} picture could not be used ({exc.code}).") from exc
    path = (config.ASSET_STORAGE_DIR.resolve() / record["storage_key"]) if record else None
    if path is None or not path.is_file() or path.stat().st_size > MAX_INPUT_BYTES:
        raise ProviderAdapterError("LOCAL_VTON_INPUT_UNAVAILABLE", f"The {side} picture is missing or too large.")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != record["checksum_sha256"]:
        raise ProviderAdapterError("LOCAL_VTON_INPUT_UNAVAILABLE", f"The {side} picture changed on disk.")
    return raw


class LocalVtonProvider:
    name = "local_vton"
    model = "fashn-vton-1.5"
    needs_public_input_urls = False
    supports_idempotency = False
    supports_lookup_by_client_key = False

    def describe_capabilities(self) -> list[str]:
        return ["TRY_ON_IMAGE"]

    def __init__(self, model_id: str | None = None):
        if not config.LOCAL_VTON_BASE_URL:
            raise RuntimeError("LOCAL_VTON_BASE_URL is not configured on the server.")
        if model_id not in (None, self.model):
            raise RuntimeError("The local engine runs fashn-vton-1.5 only.")
        self.base_url = config.LOCAL_VTON_BASE_URL
        self.headers = {"X-Local-Token": config.LOCAL_VTON_TOKEN} if config.LOCAL_VTON_TOKEN else {}

    def validate_request(self, payload: dict) -> None:
        if not payload.get("model_item_id") or not payload.get("garment_item_id"):
            raise ValueError("The local engine needs a model picture and a garment picture picked from the library.")
        if payload.get("edit"):
            raise ValueError("Garment edits are not supported by the local engine.")

    async def start(self, payload: dict) -> dict:
        person, garment = _read_item(payload, "model"), _read_item(payload, "garment")
        category = _CATEGORY.get(payload.get("category") or "auto", "tops")
        form = {"category": category}
        fit_hint = str(payload.get("fit_hint") or "").strip()
        if fit_hint in FIT_HINTS:
            form["fit_hint"] = fit_hint
        extra = str(payload.get("extra") or "").strip()[:MAX_EXTRA_CHARS]
        if extra:
            form["extra"] = extra
        seed = payload.get("seed")      # PR #305: optional re-roll seed; absent -> the engine keeps its default (VTON_SEED, 42)
        if seed is not None:
            form["seed"] = str(seed)
        try:
            async with httpx.AsyncClient(timeout=config.HTTP_TIMEOUT_SECONDS) as client:
                response = await client.post(
                    f"{self.base_url}/jobs", headers=self.headers, data=form,
                    files={"person": ("person", person, "application/octet-stream"),
                           "garment": ("garment", garment, "application/octet-stream")})
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            raise ProviderAdapterError("LOCAL_VTON_HTTP_ERROR", "The local engine refused the request.",
                                       retryable=status == 429 or status >= 500) from exc
        except (httpx.HTTPError, ValueError) as exc:
            # Connection lost or unreadable answer: the engine may have accepted the job, so the outcome is unknown (never replayed).
            raise ProviderAdapterError("LOCAL_VTON_UNREACHABLE", "The local engine could not be reached.",
                                       retryable=True, outcome_unknown=True) from exc
        request_id = data.get("id") if isinstance(data, dict) else None
        if not isinstance(request_id, str) or not _ID.match(request_id):
            raise ProviderAdapterError("LOCAL_VTON_BAD_ANSWER", "The local engine answer had no valid job id.", outcome_unknown=True)
        return {"request_id": request_id, "status": "running"}

    async def status(self, request_id: str) -> dict:
        if not isinstance(request_id, str) or not _ID.match(request_id):
            raise ProviderAdapterError("LOCAL_VTON_BAD_ANSWER", "Invalid local engine job id.")
        try:
            async with httpx.AsyncClient(timeout=config.HTTP_TIMEOUT_SECONDS) as client:
                response = await client.get(f"{self.base_url}/jobs/{request_id}", headers=self.headers)
                if response.status_code == 404:   # the engine was restarted: its jobs live in memory only
                    return {"request_id": request_id, "status": "failed", "output_url": None, "raw_status": "gone",
                            "message": "The local engine no longer has this job (it was restarted).", "retry_after_seconds": None}
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            raise ProviderAdapterError("PROVIDER_RATE_LIMITED" if code == 429 else "PROVIDER_POLL_HTTP_ERROR",
                                       "Local engine status polling returned an HTTP error.", retryable=code == 429 or code >= 500) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderAdapterError("LOCAL_VTON_UNREACHABLE", "The local engine could not be reached.", retryable=True) from exc
        raw = str((data or {}).get("status") or "").lower()
        if raw == "succeeded":
            return {"request_id": request_id, "status": "succeeded", "output_url": f"https://{PSEUDO_HOST}/result/{request_id}.png",
                    "message": None, "raw_status": raw, "retry_after_seconds": None}
        if raw == "failed":
            return {"request_id": request_id, "status": "failed", "output_url": None, "raw_status": raw,
                    "message": "The local engine could not complete this generation.", "retry_after_seconds": None}
        return {"request_id": request_id, "status": "running", "output_url": None, "raw_status": raw,
                "message": None, "retry_after_seconds": None}
