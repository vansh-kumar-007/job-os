"""Tier 2 Google Gemini Developer API Free Tier Provider (Zero-Cost Locked & Privacy-Aware)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import time
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.core.helpers import utc_now_iso
from app.db import DatabaseManager
from app.schemas.agents import ProviderId, ProviderModelInfo, ProviderStatusResponse
from app.services.agents.privacy_gate import GEMINI_FREE_TERMS_WARNING
from app.services.agents.providers.base import (
    AIGenerationRequest,
    AIGenerationResponse,
    AIProvider,
    ProviderExecutionError,
)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
GEMINI_LAST_VERIFIED_DATE = "2026-12-02"

# Verified Free Tier catalog per ai.google.dev/gemini-api/docs/models & pricing (as of 2026-12-02).
# Paid-only models (Pro, flagship Argon/Carbon, Imagen, Veo) & Grounding with Google Search ($14/1k) are STRICTLY EXCLUDED.
VERIFIED_GEMINI_FREE_MODELS: dict[str, dict[str, Any]] = {
    "gemini-3.5-flash-lite": {
        "display_name": "Gemini 3.5 Flash-Lite (Free Tier Default)",
        "free_tier_eligible": True,
        "recommended_rpd_cap": 250,
        "recommended_rpm_cap": 15,
        "notes": "Recommended free-tier Flash-Lite model verified in 2026 Google AI Studio docs ($0 input/output without Cloud Billing).",
    },
    "gemini-3.1-flash-lite": {
        "display_name": "Gemini 3.1 Flash-Lite (Free Tier)",
        "free_tier_eligible": True,
        "recommended_rpd_cap": 250,
        "recommended_rpm_cap": 15,
        "notes": "Low-latency free-tier multimodal Flash-Lite variant.",
    },
    "gemini-2.5-flash-lite": {
        "display_name": "Gemini 2.5 Flash-Lite (Legacy Free Tier)",
        "free_tier_eligible": True,
        "recommended_rpd_cap": 200,
        "recommended_rpm_cap": 15,
        "notes": "Legacy generation Flash-Lite model; prefer Gemini 3.5 Flash-Lite where active.",
    },
    "gemini-2.5-flash": {
        "display_name": "Gemini 2.5 Flash (Legacy Free Tier)",
        "free_tier_eligible": True,
        "recommended_rpd_cap": 100,
        "recommended_rpm_cap": 10,
        "notes": "Legacy Gemini 2.5 Flash free tier; monitor AI Studio deprecation schedule.",
    },
}

_PAID_MODEL_MARKERS = ("pro", "ultra", "imagen", "veo", "argon", "carbon", "gemini-4")


def validate_free_gemini_model(model_id: str) -> str:
    """Strictly allow only verified Free Tier model IDs; forbid paid tiers & upgrades."""
    cleaned = (model_id or "").strip()
    low = cleaned.lower()
    if any(m in low for m in _PAID_MODEL_MARKERS) or cleaned not in VERIFIED_GEMINI_FREE_MODELS:
        raise ProviderExecutionError(
            f"Model '{cleaned}' is blocked: only explicitly verified Free Tier Flash/Flash-Lite models are permitted ({', '.join(VERIFIED_GEMINI_FREE_MODELS.keys())}).",
            error_code="paid_or_unverified_model_blocked",
            status_code=403,
            run_status="failed",
        )
    return cleaned


def _pacific_quota_date() -> str:
    # Google AI Studio free RPD resets daily at midnight Pacific Time (UTC-8 / PST baseline)
    pt = timezone(timedelta(hours=-8))
    return datetime.now(pt).strftime("%Y-%m-%d")


class GeminiFreeProvider(AIProvider):
    """Official Google Gemini Developer API REST client enforcing strict Free Tier & zero-cost rules."""

    def __init__(
        self,
        settings: Settings,
        *,
        db: DatabaseManager | None = None,
        enabled: bool = False,
        selected_model: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._db = db
        self._enabled = enabled
        self._selected_model = (selected_model or settings.gemini_default_model or "gemini-3.5-flash-lite").strip()
        self._transport = transport

    def provider_id(self) -> ProviderId:
        return "gemini_free"

    def _raw_key(self) -> str | None:
        if self._settings.gemini_api_key is None:
            return None
        val = self._settings.gemini_api_key.get_secret_value().strip()
        return val or None

    def _quota_snapshot(self, model_id: str) -> dict[str, Any]:
        qdate = _pacific_quota_date()
        meta = VERIFIED_GEMINI_FREE_MODELS.get(model_id, {})
        cap_rpd = meta.get("recommended_rpd_cap", 250)
        cap_rpm = meta.get("recommended_rpm_cap", 15)
        info: dict[str, Any] = {
            "quota_date_pt": qdate,
            "requests_today": 0,
            "tokens_today": 0,
            "requests_this_minute": 0,
            "advisory_daily_cap": cap_rpd,
            "advisory_rpm_cap": cap_rpm,
            "quota_exhausted_until": None,
            "exhausted": False,
        }
        if self._db is None:
            return info
        with self._db.connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM agent_provider_quotas
                WHERE provider = 'gemini_free' AND model_name = ? AND quota_date = ?;
                """,
                (model_id, qdate),
            ).fetchone()
            if row is not None:
                now_iso = utc_now_iso()
                exhausted_until = row["quota_exhausted_until"]
                info.update(
                    {
                        "requests_today": int(row["requests_today"]),
                        "tokens_today": int(row["tokens_today"]),
                        "requests_this_minute": int(row["requests_this_minute"]),
                        "quota_exhausted_until": exhausted_until,
                        "exhausted": bool(exhausted_until and exhausted_until > now_iso),
                    }
                )
        return info

    def _record_quota_usage(self, model_id: str, total_tokens: int, *, rate_limited: bool = False) -> None:
        if self._db is None:
            return
        qdate = _pacific_quota_date()
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        min_win = now_dt.strftime("%Y-%m-%dT%H:%M")
        exhausted_until = (now_dt + timedelta(minutes=15)).isoformat() if rate_limited else None

        with self._db.transaction() as conn:
            row = conn.execute(
                """
                SELECT * FROM agent_provider_quotas
                WHERE provider = 'gemini_free' AND model_name = ? AND quota_date = ?;
                """,
                (model_id, qdate),
            ).fetchone()
            if row is None:
                conn.execute(
                    """
                    INSERT INTO agent_provider_quotas (
                        provider, model_name, quota_date, requests_today, tokens_today,
                        last_minute_window, requests_this_minute, last_rate_limited_at,
                        quota_exhausted_until, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        "gemini_free",
                        model_id,
                        qdate,
                        1 if not rate_limited else 0,
                        total_tokens,
                        min_win,
                        1 if not rate_limited else 0,
                        now if rate_limited else None,
                        exhausted_until,
                        now,
                    ),
                )
            else:
                rpm_cnt = (int(row["requests_this_minute"]) + 1) if row["last_minute_window"] == min_win else 1
                conn.execute(
                    """
                    UPDATE agent_provider_quotas
                    SET requests_today = requests_today + ?,
                        tokens_today = tokens_today + ?,
                        last_minute_window = ?,
                        requests_this_minute = ?,
                        last_rate_limited_at = COALESCE(?, last_rate_limited_at),
                        quota_exhausted_until = COALESCE(?, quota_exhausted_until),
                        updated_at = ?
                    WHERE id = ?;
                    """,
                    (
                        0 if rate_limited else 1,
                        total_tokens,
                        min_win,
                        rpm_cnt,
                        now if rate_limited else None,
                        exhausted_until,
                        now,
                        row["id"],
                    ),
                )

    def health_check(self) -> ProviderStatusResponse:
        key = self._raw_key()
        try:
            valid_model = validate_free_gemini_model(self._selected_model)
            model_valid = True
            model_err = None
        except ProviderExecutionError as exc:
            valid_model = self._selected_model
            model_valid = False
            model_err = exc.message

        quota = self._quota_snapshot(valid_model)

        if not key:
            status = "disabled" if not self._enabled else "misconfigured"
            msg = "GEMINI_API_KEY is not set in local .env (optional free-tier cloud provider)."
            hint = "Add GEMINI_API_KEY in D:\\JobOS\\.env manually and enable Gemini in Preferences only if you consent to Google Free Tier terms."
        elif not self._enabled:
            status = "disabled"
            msg = "GEMINI_API_KEY is configured, but Gemini Cloud Assist is disabled by privacy default."
            hint = "Enable opt-in Gemini Cloud Assist in AI Provider Preferences to allow explicitly approved non-sensitive or redacted requests."
        elif not model_valid:
            status = "misconfigured"
            msg = model_err or "Configured model is not verified for Free Tier."
            hint = "Select gemini-3.5-flash-lite or another verified free-tier Flash model."
        elif quota.get("exhausted"):
            status = "quota_exhausted"
            msg = "Local quota tracker indicates Gemini free-tier quota cooldown after rate limiting (HTTP 429)."
            hint = "Use Local Ollama or Deterministic Engine until daily/minute quota resets."
        else:
            status = "available"
            msg = f"Ready (Free Tier opt-in, billing & Search Grounding strictly locked OFF, model {valid_model})."
            hint = None

        return ProviderStatusResponse(
            provider_id="gemini_free",
            display_name="Google Gemini API (Free Tier)",
            status=status,
            enabled=self._enabled,
            configured=bool(key),
            local_only=False,
            endpoint=GEMINI_API_BASE,
            executable_found=None,
            service_running=None,
            selected_model=valid_model,
            available_models=self.list_available_models(),
            candidate_recommendations=[],
            free_tier_verified=model_valid,
            last_verified_date=GEMINI_LAST_VERIFIED_DATE,
            quota_status={
                **quota,
                "grounding_disabled": self._settings.gemini_disable_grounding,
                "billing_locked_off": True,
            },
            privacy_warning=GEMINI_FREE_TERMS_WARNING,
            status_message=msg,
            action_hint=hint,
            credentials_present=bool(key),
        )

    def list_available_models(self) -> list[ProviderModelInfo]:
        return [
            ProviderModelInfo(
                model_id=mid,
                display_name=info["display_name"],
                installed=False,
                running=False,
                license_name="Google Gemini API Additional Terms (Free Tier — No Cloud Billing)",
                free_tier_eligible=True,
                recommended_for_hardware=False,
                notes=info["notes"],
            )
            for mid, info in VERIFIED_GEMINI_FREE_MODELS.items()
        ]

    def _preflight_guard(self, request: AIGenerationRequest) -> tuple[str, str]:
        if not self._settings.gemini_disable_grounding:
            raise ProviderExecutionError(
                "Security lock violated: GEMINI_DISABLE_GROUNDING must remain true to prevent billable Search queries.",
                error_code="billing_protection_blocked",
                status_code=403,
                run_status="failed",
            )
        if not self._enabled:
            raise ProviderExecutionError(
                "Gemini Free Tier cloud provider is currently disabled.",
                error_code="provider_disabled",
                status_code=403,
                run_status="provider_unavailable",
            )
        key = self._raw_key()
        if not key:
            raise ProviderExecutionError(
                "GEMINI_API_KEY is not configured.",
                error_code="missing_api_key",
                status_code=401,
                run_status="provider_unavailable",
            )
        model = validate_free_gemini_model(request.model_name or self._selected_model)
        quota = self._quota_snapshot(model)
        if quota.get("exhausted"):
            raise ProviderExecutionError(
                f"Gemini Free Tier quota for '{model}' is currently in rate-limit cooldown.",
                error_code="quota_exhausted",
                status_code=429,
                run_status="quota_exhausted",
            )
        return key, model

    def _call_generate(
        self,
        request: AIGenerationRequest,
        *,
        json_schema: dict[str, Any] | None = None,
    ) -> tuple[str, str, dict[str, Any], int]:
        key, model = self._preflight_guard(request)

        # Explicitly build payload with ZERO billable features (no tools/google_search, no cachedContent)
        gen_config: dict[str, Any] = {
            "temperature": request.temperature,
            "maxOutputTokens": request.max_output_tokens,
        }
        if json_schema is not None:
            gen_config["responseMimeType"] = "application/json"
            # Strip $defs / $schema unsupported top keys for OpenAPI schema compatibility if present cleanly
            gen_config["responseSchema"] = _simplify_json_schema_for_gemini(json_schema)

        body: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": request.prompt}]}],
            "generationConfig": gen_config,
        }
        if request.system_instruction:
            body["systemInstruction"] = {"parts": [{"text": request.system_instruction}]}

        url = f"{GEMINI_API_BASE}/models/{model}:generateContent"
        t0 = time.perf_counter()
        try:
            with httpx.Client(
                timeout=float(request.timeout_seconds),
                transport=self._transport,
                follow_redirects=False,
            ) as cli:
                resp = cli.post(
                    url,
                    headers={"Content-Type": "application/json", "x-goog-api-key": key},
                    json=body,
                )
        except httpx.TimeoutException as exc:
            raise ProviderExecutionError(
                f"Gemini API request timed out after {request.timeout_seconds}s.",
                error_code="timeout",
                status_code=504,
                run_status="failed",
            ) from exc
        except (httpx.ConnectError, OSError) as exc:
            raise ProviderExecutionError(
                "Gemini API network connection failed.",
                error_code="provider_unavailable",
                status_code=503,
                run_status="provider_unavailable",
            ) from exc

        duration_ms = max(0, int((time.perf_counter() - t0) * 1000))

        # Strict safe error mapping — NEVER include API key in messages!
        if resp.status_code == 401:
            raise ProviderExecutionError(
                "Gemini API authentication failed (HTTP 401). Check GEMINI_API_KEY cleanly.",
                error_code="auth_failed",
                status_code=401,
                run_status="failed",
            )
        if resp.status_code == 403:
            raise ProviderExecutionError(
                "Gemini API access denied (HTTP 403) — verify Free Tier project permissions.",
                error_code="auth_forbidden",
                status_code=403,
                run_status="failed",
            )
        if resp.status_code == 429:
            self._record_quota_usage(model, 0, rate_limited=True)
            raise ProviderExecutionError(
                "Gemini Free Tier quota exhausted (HTTP 429). Zero-retry policy enforced; falling back if permitted.",
                error_code="quota_exhausted",
                status_code=429,
                run_status="quota_exhausted",
            )
        if resp.status_code == 404:
            raise ProviderExecutionError(
                f"Gemini model '{model}' was unavailable or deprecated (HTTP 404).",
                error_code="model_not_found",
                status_code=404,
                run_status="provider_unavailable",
            )
        if resp.status_code >= 400:
            raise ProviderExecutionError(
                f"Gemini API returned HTTP {resp.status_code}.",
                error_code="provider_error",
                status_code=502,
                run_status="failed",
            )

        try:
            data = resp.json()
        except json.JSONDecodeError as exc:
            raise ProviderExecutionError(
                "Gemini API returned malformed non-JSON HTTP payload.",
                error_code="malformed_output",
                status_code=502,
                run_status="failed",
            ) from exc

        text = _extract_gemini_candidate_text(data)
        if not text:
            raise ProviderExecutionError(
                "Gemini API returned empty candidate response.",
                error_code="malformed_output",
                status_code=502,
                run_status="failed",
            )

        usage_meta = data.get("usageMetadata") if isinstance(data, dict) else {}
        if not isinstance(usage_meta, dict):
            usage_meta = {}
        prompt_t = int(usage_meta.get("promptTokenCount") or 0)
        cand_t = int(usage_meta.get("candidatesTokenCount") or 0)
        total_t = int(usage_meta.get("totalTokenCount") or (prompt_t + cand_t))
        usage = {
            "prompt_tokens": prompt_t,
            "completion_tokens": cand_t,
            "total_tokens": total_t,
            "cost_inr": 0,
        }
        self._record_quota_usage(model, total_t, rate_limited=False)
        return text, model, usage, duration_ms

    def generate_text(self, request: AIGenerationRequest) -> AIGenerationResponse:
        text, model, usage, ms = self._call_generate(request)
        return AIGenerationResponse(
            provider_id="gemini_free",
            model_name=model,
            text_output=text,
            structured_output=None,
            token_usage=usage,
            duration_ms=ms,
            is_ai_generated=True,
        )

    def generate_structured(
        self,
        request: AIGenerationRequest,
        schema: type[BaseModel],
    ) -> AIGenerationResponse:
        text, model, usage, ms = self._call_generate(
            request, json_schema=schema.model_json_schema()
        )
        cleaned = text.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            cleaned = "\n".join(lines).strip()
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise ProviderExecutionError(
                f"Gemini returned invalid structured JSON: {exc.msg}",
                error_code="malformed_output",
                status_code=422,
                run_status="failed",
            ) from exc
        if not isinstance(parsed, dict):
            raise ProviderExecutionError(
                "Gemini structured response must be a JSON object.",
                error_code="malformed_output",
                status_code=422,
                run_status="failed",
            )
        try:
            validated = schema(**parsed)
        except ValidationError as exc:
            raise ProviderExecutionError(
                "Gemini structured output failed Pydantic schema validation.",
                error_code="malformed_output",
                status_code=422,
                run_status="failed",
                details={"errors": exc.errors()},
            ) from exc
        return AIGenerationResponse(
            provider_id="gemini_free",
            model_name=model,
            text_output=text,
            structured_output=validated.model_dump(),
            token_usage=usage,
            duration_ms=ms,
            is_ai_generated=True,
        )

    def supports_streaming(self) -> bool:
        return True


def _extract_gemini_candidate_text(data: dict[str, Any]) -> str | None:
    cands = data.get("candidates")
    if not isinstance(cands, list) or not cands:
        return None
    first = cands[0]
    if not isinstance(first, dict):
        return None
    content = first.get("content")
    if not isinstance(content, dict):
        return None
    parts = content.get("parts")
    if not isinstance(parts, list):
        return None
    texts = [p["text"] for p in parts if isinstance(p, dict) and isinstance(p.get("text"), str)]
    joined = "".join(texts).strip()
    return joined or None


def _simplify_json_schema_for_gemini(schema: dict[str, Any]) -> dict[str, Any]:
    """Convert Pydantic JSON Schema cleanly to Gemini-compatible OpenAPI schema subset."""
    props = schema.get("properties")
    if not isinstance(props, dict):
        return {"type": "OBJECT", "properties": {}}
    out_props: dict[str, Any] = {}
    type_map = {"string": "STRING", "integer": "INTEGER", "number": "NUMBER", "boolean": "BOOLEAN", "array": "ARRAY", "object": "OBJECT"}
    for name, meta in props.items():
        if not isinstance(meta, dict):
            continue
        t_raw = str(meta.get("type", "string")).lower()
        item: dict[str, Any] = {"type": type_map.get(t_raw, "STRING")}
        if t_raw == "array" and isinstance(meta.get("items"), dict):
            sub_t = str(meta["items"].get("type", "string")).lower()
            item["items"] = {"type": type_map.get(sub_t, "STRING")}
        out_props[name] = item
    req = [r for r in (schema.get("required") or []) if r in out_props]
    out: dict[str, Any] = {"type": "OBJECT", "properties": out_props}
    if req:
        out["required"] = req
    return out
