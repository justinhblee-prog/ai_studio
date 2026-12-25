import re
import unicodedata
from typing import Any, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator

_LABEL_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,19}$")
JobStatus = Literal["queued", "running", "post_processing", "succeeded", "failed"]
# PR #303 (opt-in, applied by the local PC engine only): the top-crop hint whitelist and the free-text addition length.
FIT_HINTS = ("cropped_waist",)
MAX_EXTRA_CHARS = 240

class GarmentEditIn(BaseModel):
    """Request H: change the picked garment's colour, fabric or pattern before the try-on. The value is checked by ``app.garment_edit.check`` (same shapes as ``garment_edit.apply``)."""
    model_config = ConfigDict(extra="forbid")
    kind: Literal["color", "fabric", "pattern"]
    value: Any


class CreateTryOnJob(BaseModel):
    workspace_id: str = Field(min_length=2, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]+$")
    # Each side is EITHER an https address (as before) OR a picked "my library" item id (R-046): the server then signs a short-lived
    # address at dispatch time, so no signed address is ever stored with the job and a queue wait cannot let it expire.
    model_image_url: Optional[HttpUrl] = None
    garment_image_url: Optional[HttpUrl] = None
    model_item_id: Optional[str] = Field(default=None, min_length=4, max_length=80)
    garment_item_id: Optional[str] = Field(default=None, min_length=4, max_length=80)
    category: Literal["tops", "bottoms", "one-pieces", "outfit", "outerwear", "hat", "bag", "auto"] = "auto"
    mode: Literal["performance", "balanced", "quality"] = "balanced"
    resolution: Literal["1k", "2k", "4k"] = "2k"
    output_format: Literal["png", "jpeg"] = "png"
    prompt: Optional[str] = Field(default=None, max_length=500)
    # R-059: the homepage's art style, region and an English prompt prefix. Only the SHAPE is checked (the catalogue belongs to the design window);
    # the prefix is stored and returned as written (length and control characters only), never interpreted and not sent to a provider.
    style: Optional[str] = Field(default=None, max_length=20)
    region: Optional[str] = Field(default=None, max_length=20)
    prompt_prefix: Optional[str] = Field(default=None, max_length=400)
    edit: Optional[GarmentEditIn] = None      # needs garment_item_id (a library garment); the original asset is never changed
    # PR #303: opt-in top-crop hint and short free-text addition for the local engine. Left out / empty -> the payload gains no key at all.
    fit_hint: Optional[Literal["", "cropped_waist"]] = None
    extra: Optional[str] = Field(default=None, max_length=2000)
    # PR #305: optional re-roll seed (the site's "make another version" button). Left out -> the engine default (VTON_SEED, 42) is unchanged.
    seed: Optional[int] = None

    @field_validator("fit_hint")
    @classmethod
    def blank_fit_hint(cls, value):
        return (value or "").strip() or None

    @field_validator("extra")
    @classmethod
    def trim_extra(cls, value):
        if value is None:
            return None
        return value.strip()[:MAX_EXTRA_CHARS] or None

    @field_validator("seed")
    @classmethod
    def seed_range(cls, value):
        if value is not None and not (0 <= value <= 2147483647):
            raise ValueError("seed must be between 0 and 2147483647")
        return value

    @field_validator("style", "region")
    @classmethod
    def label_shape(cls, value):
        if value is None:
            return value
        if not _LABEL_RE.match(value):
            raise ValueError("use lowercase letters, digits and hyphens (at most 20 characters, starting with a letter or digit)")
        return value

    @field_validator("prompt_prefix")
    @classmethod
    def prefix_shape(cls, value):
        if value is None:
            return value
        if any(unicodedata.category(ch) == "Cc" and ch not in "\n\t" for ch in value):
            raise ValueError("control characters are not allowed")
        value = value.strip()
        return value or None

    @field_validator("model_image_url", "garment_image_url")
    @classmethod
    def require_https(cls, value):
        if value is not None and value.scheme != "https":
            raise ValueError("Image URLs must use HTTPS")
        return value

    @model_validator(mode="after")
    def one_source_per_side(self):
        for side in ("model", "garment"):
            url, item = getattr(self, f"{side}_image_url"), getattr(self, f"{side}_item_id")
            if (url is None) == (item is None):
                raise ValueError(f"give exactly one of {side}_image_url or {side}_item_id")
        return self

class JobResponse(BaseModel):
    job_id: str
    status: JobStatus
    provider: str
    model: Optional[str] = None
    provider_request_id: Optional[str] = None
    output_url: Optional[str] = None
    error_code: Optional[str] = None
    message: Optional[str] = None
    style: Optional[str] = None
    region: Optional[str] = None
    prompt_prefix: Optional[str] = None
    edit: Optional[dict] = None

class EngineInfo(BaseModel):
    provider: str
    model: str
    mode: str
    configured: bool
    note: str


class ReconcileProviderSubmission(BaseModel):
    action: Literal["attach_request_id", "confirm_not_submitted"]
    reason: str = Field(min_length=12, max_length=1000)
    provider_request_id: Optional[str] = Field(default=None, min_length=1, max_length=256)

    @field_validator("provider_request_id")
    @classmethod
    def trim_request_id(cls, value: Optional[str]) -> Optional[str]:
        return value.strip() if value else value


class RetryPollTaskRequest(BaseModel):
    workspace_id: str = Field(min_length=2, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]+$")
    reason: str = Field(min_length=12, max_length=1000)


class CancelGenerationJobRequest(BaseModel):
    model_config = {"extra": "forbid"}
    reason: Optional[str] = Field(default=None, max_length=500)
