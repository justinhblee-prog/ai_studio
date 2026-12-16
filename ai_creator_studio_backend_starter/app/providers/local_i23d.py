"""Self-hosted picture -> 3D model (TripoSR, MIT) on the operator's own PC (``tools/local_i23d_service.py``), as an image-to-3D provider (lane 5).

DEMO / PoC ONLY: no paid call and no third party, but a single-picture reconstruction guesses the unseen back and sides, so the result is an ESTIMATE, never a measured model.
Switched on by ``PROVIDER_MODE=local_vton`` plus ``LOCAL_I23D_BASE_URL`` (see app/three_d_jobs.py); every other PROVIDER_MODE keeps failing closed.
"""
from __future__ import annotations

import httpx

from app import config
from app.providers.base import ProviderAdapterError

MAX_GLB_BYTES = 60 * 1024 * 1024


class LocalImageTo3D:
    name = "local_i23d"
    model = "triposr"

    def __init__(self):
        if not config.LOCAL_I23D_BASE_URL:
            raise RuntimeError("LOCAL_I23D_BASE_URL is not configured on the server.")
        self.base_url = config.LOCAL_I23D_BASE_URL
        self.headers = {"X-Local-Token": config.LOCAL_I23D_TOKEN} if config.LOCAL_I23D_TOKEN else {}

    async def convert(self, image_bytes: bytes) -> bytes:
        if not image_bytes:
            raise ValueError("empty picture")
        try:
            async with httpx.AsyncClient(timeout=config.LOCAL_I23D_TIMEOUT_SECONDS) as client:
                response = await client.post(f"{self.base_url}/convert", headers=self.headers,
                                             files={"image": ("image", image_bytes, "application/octet-stream")})
                response.raise_for_status()
                data = response.content
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            raise ProviderAdapterError("LOCAL_I23D_HTTP_ERROR", "The local 3D engine refused the request.",
                                       retryable=status == 429 or status >= 500) from exc
        except httpx.HTTPError as exc:
            raise ProviderAdapterError("LOCAL_I23D_UNREACHABLE", "The local 3D engine could not be reached.", retryable=True) from exc
        if not data or len(data) > MAX_GLB_BYTES or data[:4] != b"glTF":
            raise ProviderAdapterError("LOCAL_I23D_BAD_ANSWER", "The local 3D engine did not return a .glb file.")
        return data
