import os
from pathlib import Path

PROVIDER_MODE = os.getenv("PROVIDER_MODE", "mock").strip().lower()
PROVIDER_ROUTING_MODE = os.getenv("PROVIDER_ROUTING_MODE", "MANUAL").strip().upper()
FASHN_API_KEY = os.getenv("FASHN_API_KEY", "")
FASHN_BASE_URL = os.getenv("FASHN_BASE_URL", "https://api.fashn.ai").rstrip("/")
FASHN_MODEL = os.getenv("FASHN_MODEL", "tryon-v1.6").strip().lower()
HTTP_TIMEOUT_SECONDS = float(os.getenv("HTTP_TIMEOUT_SECONDS", "30"))
OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", "./outputs")).resolve()
MAX_OUTPUT_BYTES = int(os.getenv("MAX_OUTPUT_BYTES", str(25 * 1024 * 1024)))
# Exact host allowlist. Add a host only after verifying it is an official provider output host.
FASHN_OUTPUT_HOSTS = tuple(
    host.strip().lower() for host in os.getenv("FASHN_OUTPUT_HOSTS", "cdn.fashn.ai,media.fashn.ai").split(",") if host.strip()
)
# Local PC engine (tools/local_vton_service.py, PROVIDER_MODE=local_vton): demo / PoC only. Empty base address = the provider is not configured.
LOCAL_VTON_BASE_URL = os.getenv("LOCAL_VTON_BASE_URL", "").strip().rstrip("/")   # e.g. http://host.docker.internal:8900
LOCAL_VTON_TOKEN = os.getenv("LOCAL_VTON_TOKEN", "")                              # optional shared secret sent as X-Local-Token
# Local PC picture -> 3D engine (tools/local_i23d_service.py, TripoSR): demo / PoC only, used by lane 5 (three_d_jobs) when PROVIDER_MODE=local_vton.
LOCAL_I23D_BASE_URL = os.getenv("LOCAL_I23D_BASE_URL", "").strip().rstrip("/")   # e.g. http://host.docker.internal:8901
LOCAL_I23D_TOKEN = os.getenv("LOCAL_I23D_TOKEN", "")
LOCAL_I23D_TIMEOUT_SECONDS = float(os.getenv("LOCAL_I23D_TIMEOUT_SECONDS", "300"))   # one conversion takes about 10-70 s on the PC GPU (first call loads the cut-out model)
ASSET_STORAGE_DIR = Path(os.getenv("ASSET_STORAGE_DIR", "./private_assets")).resolve()
ASSET_DATABASE_PATH = Path(os.getenv("ASSET_DATABASE_PATH", "./assets.sqlite3")).resolve()
GENERATION_DATABASE_PATH = Path(os.getenv("GENERATION_DATABASE_PATH")).resolve() if os.getenv("GENERATION_DATABASE_PATH") else None
ASSET_MAX_UPLOAD_BYTES = int(os.getenv("ASSET_MAX_UPLOAD_BYTES", str(100 * 1024 * 1024)))
ASSET_PREVIEW_TTL_SECONDS = int(os.getenv("ASSET_PREVIEW_TTL_SECONDS", "300"))
ASSET_SIGNING_SECRET = os.getenv("ASSET_SIGNING_SECRET", "")
# R-032: the platform-owned default asset library. Its files live in their own folder, outside every workspace's private storage.
LIBRARY_STORAGE_DIR = Path(os.getenv("LIBRARY_STORAGE_DIR", "./library_assets")).resolve()
LIBRARY_IMPORT_DAILY_LIMIT = int(os.getenv("LIBRARY_IMPORT_DAILY_LIMIT", "200"))  # imports per workspace per 24h (429 beyond it)
# L-04 / D2: image uploads must declare rights (and likeness consent if a person is shown). ON by default; set ASSET_REQUIRE_RIGHTS_CONFIRMATION=0 only for old clients.
def env_flag(value: str | None) -> bool:
    """True only for an explicit opt-in value; unset, empty or unknown text is False."""
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def env_flag_default_on(value: str | None) -> bool:
    """True unless the value is an explicit off ("0", "false", "no", "off"); unset or unknown text keeps it ON (fail safe)."""
    return str("1" if value is None else value).strip().lower() not in {"0", "false", "no", "off"}


ASSET_REQUIRE_RIGHTS_CONFIRMATION = env_flag_default_on(os.getenv("ASSET_REQUIRE_RIGHTS_CONFIRMATION"))
# L-02: when true, an authenticated user who has not accepted the current legal document versions is refused (403
# LEGAL_ACCEPTANCE_REQUIRED) on every route except the ones needed to accept, withdraw consent or request deletion. Default off.
LEGAL_REQUIRE_ACCEPTANCE = env_flag(os.getenv("LEGAL_REQUIRE_ACCEPTANCE"))

def asset_api_tokens() -> dict[str, str]:
    """Return configured bearer-token -> user-id mappings; no development token is implicit."""
    result: dict[str, str] = {}
    for entry in os.getenv("ASSET_API_TOKENS", "").split(","):
        if ":" not in entry:
            continue
        token, user_id = entry.split(":", 1)
        if token.strip() and user_id.strip():
            result[token.strip()] = user_id.strip()
    return result

APP_CORS_ORIGINS = tuple(origin.strip() for origin in os.getenv("APP_CORS_ORIGINS", "").split(",") if origin.strip())
# First-party browser apps that may call this API cross-origin (exact origins, never a wildcard). The NEXUS workspace
# (justinhblee-prog/nexus_ai) calls /health and /v1/* from its own Vercel origin with the same bearer token, so its origin
# is allowed without the operator having to repeat it in APP_CORS_ORIGINS. PREVIEW_ALLOWED_ORIGINS (signed image links,
# R-035) stays limited to the origins the operator configures for this application.
FIRST_PARTY_CORS_ORIGINS = ("https://neural-network-justinhblee-9540.vercel.app",)


def cors_allow_origins(app_origins: tuple[str, ...], first_party: tuple[str, ...] = FIRST_PARTY_CORS_ORIGINS) -> tuple[str, ...]:
    """Exact, de-duplicated CORS allowlist: first-party apps first, then APP_CORS_ORIGINS."""
    values: list[str] = []
    for origin in (*first_party, *app_origins):
        normalized = origin.strip().rstrip("/")
        if normalized and normalized not in values:
            values.append(normalized)
    return tuple(values)


CORS_ALLOW_ORIGINS = cors_allow_origins(APP_CORS_ORIGINS)
# R-035: image protection. Signed preview links may only be fetched by pages of this application: when allowed origins are configured
# (APP_CORS_ORIGINS) a request must carry a matching Origin or Referer header (PREVIEW_REQUIRE_ORIGIN=0 switches the check off).
PREVIEW_REQUIRE_ORIGIN = env_flag_default_on(os.getenv("PREVIEW_REQUIRE_ORIGIN"))
PREVIEW_ALLOWED_ORIGINS = tuple(o.rstrip("/") for o in APP_CORS_ORIGINS)
# R-045 "my library" (workspace-owned items): proposed limits, change by environment.
WORKSPACE_LIBRARY_MAX_ITEMS = int(os.getenv("WORKSPACE_LIBRARY_MAX_ITEMS", "500"))
WORKSPACE_LIBRARY_MAX_3D = int(os.getenv("WORKSPACE_LIBRARY_MAX_3D", "50"))
WORKSPACE_LIBRARY_MAX_3D_BYTES = int(os.getenv("WORKSPACE_LIBRARY_MAX_3D_BYTES", str(50 * 1024 * 1024)))
# R-046: try-on inputs picked from "my library" are turned into SHORT-LIVED signed https addresses only when the job is dispatched.
PUBLIC_API_BASE_URL = os.getenv("PUBLIC_API_BASE_URL", "").strip().rstrip("/")   # e.g. https://api.example.com (needed for a real provider)
TRYON_INPUT_URL_TTL_SECONDS = int(os.getenv("TRYON_INPUT_URL_TTL_SECONDS", "600"))
# R-048 "ask in words": INTERPRETER_MODE=rules (default, local) | llm (needs a connected adapter; none exists yet, so it falls back to rules, flagged).
ASSIST_INTERPRETER_MODE = os.getenv("ASSIST_INTERPRETER_MODE", "rules").strip().lower()
ASSIST_PER_MINUTE = int(os.getenv("ASSIST_PER_MINUTE", "30"))            # per user, every interpreter
ASSIST_LLM_DAILY_LIMIT = int(os.getenv("ASSIST_LLM_DAILY_LIMIT", "200"))  # per workspace, only external (llm) interpretations
VIDEO_DAILY_LIMIT = int(os.getenv("VIDEO_DAILY_LIMIT", "20"))   # R-050: video jobs per workspace per 24h (proposal; also bounds mock storage)
COUPLE_ALLOW_CLOSE = env_flag(os.getenv("COUPLE_ALLOW_CLOSE"))   # answer 87: couples standing close or touching are accepted up to 40 % overlap (no quality guarantee); default OFF = the 4 % limit
RENDER3D_ENABLED = env_flag(os.getenv("RENDER3D_ENABLED"))   # R-ENGINE-10: the own3d 3D render job (mock); default OFF = every route answers 409 RENDER3D_CLOSED
RENDER3D_DAILY_LIMIT = int(os.getenv("RENDER3D_DAILY_LIMIT", "20"))   # render jobs per workspace per 24h (proposal)
BLENDER_PYTHON = os.getenv("BLENDER_PYTHON", "")     # E-0b: Python 3.11 with bpy (+ numpy, pydantic, Pillow) that renders the MakeHuman + Blender engine; empty = that engine is off
MH_DATA = os.getenv("MH_DATA", "")                   # E-0b: MakeHuman's makehuman/data directory (CC0 assets)
BLENDER_SAMPLES = int(os.getenv("BLENDER_SAMPLES", "24"))          # Cycles samples per picture (preview quality; about 2 s a picture on a laptop CPU)
BLENDER_TIMEOUT_S = int(os.getenv("BLENDER_TIMEOUT_S", "600"))
BLENDER_PARALLEL = int(os.getenv("BLENDER_PARALLEL", "1"))         # Blender renders at the same time on this server (each uses every core)
MARKET_REPORT_DAILY_LIMIT = int(os.getenv("MARKET_REPORT_DAILY_LIMIT", "10"))   # R-064: reports one person may file per day
WORK_ITEMS_MAX = int(os.getenv("WORK_ITEMS_MAX", "2000"))   # R-069: work items per workspace (archived ones count)
THREED_DAILY_LIMIT = int(os.getenv("THREED_DAILY_LIMIT", "20"))   # lane 5: 3D jobs per workspace per 24h (mock)
# R-067: request-rate limits (0 = that rule is off; RATE_LIMITS_ENABLED=0 turns every rule off). Conservative defaults.
RATE_LIMITS_ENABLED = env_flag_default_on(os.getenv("RATE_LIMITS_ENABLED"))
RATE_UPLOAD_USER_PER_MINUTE = int(os.getenv("RATE_UPLOAD_USER_PER_MINUTE", "30"))
RATE_UPLOAD_WORKSPACE_PER_HOUR = int(os.getenv("RATE_UPLOAD_WORKSPACE_PER_HOUR", "300"))
RATE_GENERATE_USER_PER_MINUTE = int(os.getenv("RATE_GENERATE_USER_PER_MINUTE", "10"))
RATE_GENERATE_WORKSPACE_PER_HOUR = int(os.getenv("RATE_GENERATE_WORKSPACE_PER_HOUR", "120"))
RATE_DOWNLOAD_USER_PER_MINUTE = int(os.getenv("RATE_DOWNLOAD_USER_PER_MINUTE", "60"))
RATE_REPORT_USER_PER_MINUTE = int(os.getenv("RATE_REPORT_USER_PER_MINUTE", "5"))
# R-065: data export ZIPs are kept this long, may be at most this big, and a workspace (or account) may make this many a day.
EXPORT_TTL_HOURS = int(os.getenv("EXPORT_TTL_HOURS", "24"))
EXPORT_MAX_BYTES = int(os.getenv("EXPORT_MAX_BYTES", str(200 * 1024 * 1024)))
EXPORT_DAILY_LIMIT_PER_WORKSPACE = int(os.getenv("EXPORT_DAILY_LIMIT_PER_WORKSPACE", "3"))
# R-061 (reply 41): the GPS position is removed from pictures when they are downloaded (the stored original is never changed).
STRIP_GPS_ON_DOWNLOAD = env_flag_default_on(os.getenv("STRIP_GPS_ON_DOWNLOAD"))
# R-062: the "AI-made" mark written into AI-made pictures that are downloaded. The wording is a setting: the final legal wording is pending.
AI_MARKING_ENABLED = env_flag_default_on(os.getenv("AI_MARKING_ENABLED"))
AI_MARK_TEXT_GENERATED = os.getenv("AI_MARK_TEXT_GENERATED", "AI-generated image")
AI_MARK_TEXT_EDITED = os.getenv("AI_MARK_TEXT_EDITED", "AI-edited image")
AI_MARK_TEXT_UNKNOWN = os.getenv("AI_MARK_TEXT_UNKNOWN", "AI-generated or AI-edited image")
# R-061: pictures (PNG/JPEG/WebP) may be at most this big (the general ASSET_MAX_UPLOAD_BYTES still applies to 3D files); display sizes are made on demand/at save.
IMAGE_MAX_UPLOAD_BYTES = int(os.getenv("IMAGE_MAX_UPLOAD_BYTES", str(25 * 1024 * 1024)))
THUMB_SIZES = (480, 960)
# R-057: collection of acquisition / survey values is OFF until the privacy-notice wording and the retention period are decided (legal).
CUSTOMER_STATS_COLLECTION = env_flag(os.getenv("CUSTOMER_STATS_COLLECTION"))
LIBRARY_PREVIEW_MAX_EDGE = int(os.getenv("LIBRARY_PREVIEW_MAX_EDGE", "1200"))  # library images are shown downscaled, never at original size
# Package downloads per workspace per calendar month (UTC). 0 = no limit: the value is a product decision that has not been made yet.
DOWNLOAD_MONTHLY_LIMIT = int(os.getenv("DOWNLOAD_MONTHLY_LIMIT", "0"))
# R-037: a real (external) AI provider job needs the workspace member to have acknowledged "photos are sent to an external AI service" first.
EXTERNAL_NOTICE_REQUIRED = env_flag_default_on(os.getenv("EXTERNAL_NOTICE_REQUIRED"))
# Pilot service switches (all OFF by default; only an explicit opt-in turns a service on). A service that is off is shown as a pilot preview.
FEATURE_FLAGS = ("tryon", "character", "three_d", "video", "market")
def feature_enabled(name: str) -> bool:
    return env_flag(os.getenv("FEATURE_" + name.upper()))

# Supabase Auth user endpoint is used to validate browser access tokens. The
# publishable/anon key is safe for this server-side validation call; service-role
# keys are never accepted by the browser application.
SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "").strip()

def _non_negative_int(name: str, default: int) -> int:
    raw = os.getenv(name, str(default)).strip()
    if raw == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a non-negative integer, got {raw!r}") from exc
    if value < 0:
        raise ValueError(f"{name} must be a non-negative integer, got {raw!r}")
    return value


# Cost control: maximum generation jobs a workspace may create per UTC day. 0 = unlimited (default, backward compatible).
GENERATION_DAILY_JOB_LIMIT_PER_WORKSPACE = _non_negative_int("GENERATION_DAILY_JOB_LIMIT_PER_WORKSPACE", 0)

# Deep health thresholds (GET /internal/ops/health). BACKUP_DIR is optional: where backup_restore.py writes backups.
HEALTH_DISK_WARN_FREE_PERCENT = _non_negative_int("HEALTH_DISK_WARN_FREE_PERCENT", 15)
HEALTH_DISK_FAIL_FREE_PERCENT = _non_negative_int("HEALTH_DISK_FAIL_FREE_PERCENT", 5)
HEALTH_BACKUP_MAX_AGE_HOURS = _non_negative_int("HEALTH_BACKUP_MAX_AGE_HOURS", 26)
BACKUP_DIR = Path(os.getenv("BACKUP_DIR")).resolve() if os.getenv("BACKUP_DIR", "").strip() else None
# Access log (L-05). ACCESS_LOG_DIR set -> a daily-rotating file kept for ACCESS_LOG_RETENTION_DAYS days; unset -> stdout.
# The retention default is a placeholder, not a legal decision. ACCESS_LOG_ACTOR: hash (default) | plain | none.
ACCESS_LOG_ENABLED = os.getenv("ACCESS_LOG_ENABLED", "true").strip().lower() not in {"0", "false", "no", "off"}
ACCESS_LOG_DIR = Path(os.getenv("ACCESS_LOG_DIR")).resolve() if os.getenv("ACCESS_LOG_DIR", "").strip() else None
ACCESS_LOG_RETENTION_DAYS = _non_negative_int("ACCESS_LOG_RETENTION_DAYS", 30)
if ACCESS_LOG_DIR is not None and ACCESS_LOG_RETENTION_DAYS < 1:
    raise ValueError("ACCESS_LOG_RETENTION_DAYS must be at least 1 when ACCESS_LOG_DIR is set (0 would keep every file forever)")
ACCESS_LOG_ACTOR = os.getenv("ACCESS_LOG_ACTOR", "hash").strip().lower()
if ACCESS_LOG_ACTOR not in {"hash", "plain", "none"}:
    raise ValueError("ACCESS_LOG_ACTOR must be hash, plain or none")
ACCESS_LOG_CLIENT_IP = env_flag(os.getenv("ACCESS_LOG_CLIENT_IP"))

WORKER_STALE_AFTER_SECONDS = int(os.getenv("WORKER_STALE_AFTER_SECONDS", "30"))

# Durable provider polling worker controls. Backoff is bounded; Retry-After is honored only from verified response headers.
POLL_WORKER_POLL_SECONDS = float(os.getenv("POLL_WORKER_POLL_SECONDS", "1.0"))
POLL_WORKER_LEASE_SECONDS = int(os.getenv("POLL_WORKER_LEASE_SECONDS", "90"))
POLL_RETRY_BASE_SECONDS = float(os.getenv("POLL_RETRY_BASE_SECONDS", "2"))
POLL_RETRY_MAX_SECONDS = float(os.getenv("POLL_RETRY_MAX_SECONDS", "300"))
POLL_RETRY_MAX_ATTEMPTS = int(os.getenv("POLL_RETRY_MAX_ATTEMPTS", "12"))
POLL_RETRY_AFTER_MAX_SECONDS = float(os.getenv("POLL_RETRY_AFTER_MAX_SECONDS", "900"))

# Operations monitor / alerting. Webhook delivery is disabled unless an HTTPS URL is configured.
OPS_MONITOR_POLL_SECONDS = float(os.getenv("OPS_MONITOR_POLL_SECONDS", "5"))
OPS_ALERT_WORKER_STALE_SECONDS = int(os.getenv("OPS_ALERT_WORKER_STALE_SECONDS", "45"))
OPS_ALERT_QUEUE_AGE_SECONDS = int(os.getenv("OPS_ALERT_QUEUE_AGE_SECONDS", "120"))
OPS_ALERT_WEBHOOK_URL = os.getenv("OPS_ALERT_WEBHOOK_URL", "").strip()
OPS_ALERT_WEBHOOK_TOKEN = os.getenv("OPS_ALERT_WEBHOOK_TOKEN", "").strip()
OPS_ALERT_WEBHOOK_TIMEOUT_SECONDS = float(os.getenv("OPS_ALERT_WEBHOOK_TIMEOUT_SECONDS", "5"))
OPS_ALERT_WEBHOOK_MAX_ATTEMPTS = int(os.getenv("OPS_ALERT_WEBHOOK_MAX_ATTEMPTS", "8"))
REQUIRED_WORKER_TYPES = tuple(x.strip() for x in os.getenv("REQUIRED_WORKER_TYPES", "outbox,provider_poll,output_asset_link").split(",") if x.strip())

# L-08: how many infringement reports one user may file per UTC day (each one puts a hold on someone's asset).
CONTENT_REPORT_DAILY_LIMIT = max(1, int(os.getenv("CONTENT_REPORT_DAILY_LIMIT", "20") or "20"))

# Explicit platform-level operator allowlist. Empty by default; tenant admins are not global ops admins.
OPS_ADMIN_USER_IDS = tuple(x.strip() for x in os.getenv("OPS_ADMIN_USER_IDS", "").split(",") if x.strip())

# Runtime storage selection is explicit. PostgreSQL remains disabled until its
# adapter passes the live integration gate; no DSN-based implicit switching.
DATABASE_BACKEND = os.getenv("DATABASE_BACKEND", "sqlite").strip().lower()
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
