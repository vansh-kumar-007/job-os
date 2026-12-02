"""Tier 1 Local Ollama Provider (https://docs.ollama.com/api, strict 127.0.0.1 local-only)."""

from __future__ import annotations

import json
import shutil
import time
from typing import Any
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.schemas.agents import ProviderId, ProviderModelInfo, ProviderStatusResponse
from app.services.agents.providers.base import (
    AIGenerationRequest,
    AIGenerationResponse,
    AIProvider,
    ProviderExecutionError,
)

_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

# Hardware-matched candidate recommendations for RTX 3050 6 GB VRAM + 15.71 GB RAM
# (Informational register ONLY — never auto-pulled/downloaded in P6.01!)
_RTX3050_HARDWARE_CANDIDATES: tuple[dict[str, Any], ...] = (
    {
        "model_id": "qwen2.5:3b",
        "display_name": "Qwen 2.5 3B Instruct (Q4_K_M)",
        "size_bytes": 2_000_000_000,
        "parameter_size": "3B",
        "quantization": "Q4_K_M",
        "license_name": "Apache 2.0",
        "vram_estimate_gb": 2.4,
        "ram_estimate_gb": 3.5,
        "hardware_fit_note": "Comfortably fits 6 GB RTX 3050 VRAM with fast tokens/sec; candidate for P6.02 JSON benchmark.",
    },
    {
        "model_id": "gemma3:4b",
        "display_name": "Gemma 3 4B (Q4_K_M)",
        "size_bytes": 3_300_000_000,
        "parameter_size": "4B",
        "quantization": "Q4_K_M",
        "license_name": "Gemma Terms of Use",
        "vram_estimate_gb": 3.6,
        "ram_estimate_gb": 5.0,
        "hardware_fit_note": "Fits 6 GB RTX 3050 VRAM; evaluate structured output adherence in P6.02.",
    },
    {
        "model_id": "llama3.2:3b",
        "display_name": "Llama 3.2 3B Instruct (Q4_K_M)",
        "size_bytes": 2_000_000_000,
        "parameter_size": "3B",
        "quantization": "Q4_K_M",
        "license_name": "Llama 3.2 Community License (Built with Llama notice)",
        "vram_estimate_gb": 2.5,
        "ram_estimate_gb": 3.8,
        "hardware_fit_note": "Fits 6 GB VRAM comfortably; check license terms before redistribution.",
    },
    {
        "model_id": "qwen2.5:7b",
        "display_name": "Qwen 2.5 7B Instruct (Q4_K_M)",
        "size_bytes": 4_700_000_000,
        "parameter_size": "7B",
        "quantization": "Q4_K_M",
        "license_name": "Apache 2.0",
        "vram_estimate_gb": 5.4,
        "ram_estimate_gb": 7.5,
        "hardware_fit_note": "Tight fit on 6 GB VRAM (may partially spill to 16 GB RAM); benchmark latency in P6.02.",
    },
)


def validate_local_ollama_url(raw_url: str) -> str:
    """Enforce strictly local loopback endpoints (`127.0.0.1` / `localhost` / `::1`) blocking remote clouds."""
    cleaned = (raw_url or "").strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme != "http" or not parsed.hostname:
        raise ProviderExecutionError(
            "Invalid Ollama base URL: must use http://127.0.0.1:<port> or http://localhost:<port>.",
            error_code="invalid_endpoint",
            status_code=400,
            run_status="provider_unavailable",
        )
    if parsed.username or parsed.password:
        raise ProviderExecutionError(
            "Ollama URL must not embed credentials.",
            error_code="invalid_endpoint",
            status_code=400,
            run_status="provider_unavailable",
        )
    if parsed.hostname.lower() not in _LOCAL_HOSTS:
        raise ProviderExecutionError(
            f"Blocked non-local Ollama endpoint '{parsed.hostname}'. Local inference only — cloud/remote URLs are forbidden.",
            error_code="non_local_endpoint_blocked",
            status_code=403,
            run_status="blocked_by_privacy",
        )
    return cleaned


def _infer_weight_license(model_id: str) -> str:
    low = model_id.lower()
    if low.startswith("qwen"):
        return "Apache 2.0 (verify tag license)"
    if low.startswith("deepseek"):
        return "MIT License (verify tag license)"
    if low.startswith("llama"):
        return "Llama Community License (custom terms)"
    if low.startswith("gemma"):
        return "Gemma Terms / Apache (verify version tag)"
    if low.startswith("mistral") or low.startswith("phi"):
        return "Apache 2.0 / MIT (verify tag license)"
    return "Verify individual model weight license before use"


class OllamaProvider(AIProvider):
    """Official local Ollama REST client (`127.0.0.1:11434`, never auto-installs or pulls models)."""

    def __init__(
        self,
        settings: Settings,
        *,
        preferred_model: str | None = None,
        transport: httpx.BaseTransport | None = None,
        executable_finder=shutil.which,
    ) -> None:
        self._settings = settings
        self._preferred_model = (preferred_model or settings.ollama_default_model or "").strip() or None
        self._transport = transport
        self._which = executable_finder

    def provider_id(self) -> ProviderId:
        return "ollama"

    def _safe_base_url(self) -> str:
        return validate_local_ollama_url(self._settings.ollama_base_url)

    def _client(self, timeout: float) -> httpx.Client:
        # Bypass system proxies cleanly when talking to 127.0.0.1!
        return httpx.Client(
            timeout=timeout,
            transport=self._transport,
            trust_env=False,
            follow_redirects=False,
        )

    def _candidate_list(self, installed_ids: set[str], running_ids: set[str]) -> list[ProviderModelInfo]:
        return [
            ProviderModelInfo(
                model_id=c["model_id"],
                display_name=c["display_name"],
                installed=c["model_id"] in installed_ids,
                running=c["model_id"] in running_ids,
                size_bytes=c["size_bytes"],
                parameter_size=c["parameter_size"],
                quantization=c["quantization"],
                license_name=c["license_name"],
                free_tier_eligible=True,
                recommended_for_hardware=True,
                vram_estimate_gb=c["vram_estimate_gb"],
                ram_estimate_gb=c["ram_estimate_gb"],
                hardware_fit_note=c["hardware_fit_note"],
            )
            for c in _RTX3050_HARDWARE_CANDIDATES
        ]

    def health_check(self) -> ProviderStatusResponse:
        try:
            base_url = self._safe_base_url()
        except ProviderExecutionError as exc:
            return ProviderStatusResponse(
                provider_id="ollama",
                display_name="Local Ollama",
                status="misconfigured",
                enabled=False,
                configured=False,
                local_only=True,
                endpoint=self._settings.ollama_base_url,
                executable_found=False,
                service_running=False,
                selected_model=self._preferred_model,
                available_models=[],
                candidate_recommendations=self._candidate_list(set(), set()),
                free_tier_verified=True,
                last_verified_date="2026-12-02",
                status_message=exc.message,
                action_hint="Set OLLAMA_BASE_URL strictly to http://127.0.0.1:11434.",
                credentials_present=False,
            )

        exe_found = bool(self._which("ollama"))
        installed: list[ProviderModelInfo] = []
        running_names: set[str] = set()
        service_running = False
        err_msg: str | None = None

        try:
            with self._client(timeout=2.5) as cli:
                tags_resp = cli.get(f"{base_url}/api/tags")
                if tags_resp.status_code == 200:
                    service_running = True
                    tags_data = tags_resp.json()
                    try:
                        ps_resp = cli.get(f"{base_url}/api/ps")
                        if ps_resp.status_code == 200:
                            for rm in ps_resp.json().get("models") or []:
                                if isinstance(rm, dict) and rm.get("name"):
                                    running_names.add(str(rm["name"]))
                    except Exception:
                        pass

                    for m in tags_data.get("models") or []:
                        if not isinstance(m, dict) or not m.get("name"):
                            continue
                        name = str(m["name"])
                        details = m.get("details") if isinstance(m.get("details"), dict) else {}
                        installed.append(
                            ProviderModelInfo(
                                model_id=name,
                                display_name=name,
                                installed=True,
                                running=name in running_names,
                                size_bytes=m.get("size"),
                                parameter_size=details.get("parameter_size"),
                                quantization=details.get("quantization_level"),
                                license_name=_infer_weight_license(name),
                                free_tier_eligible=True,
                                recommended_for_hardware=any(
                                    name.startswith(c["model_id"].split(":")[0])
                                    for c in _RTX3050_HARDWARE_CANDIDATES
                                ),
                            )
                        )
                else:
                    err_msg = f"Local Ollama responded with HTTP {tags_resp.status_code}."
        except (httpx.ConnectError, httpx.TimeoutException, OSError):
            err_msg = f"Local Ollama daemon is not reachable at {base_url}."

        installed_ids = {m.model_id for m in installed}
        selected = self._preferred_model
        selected_available = bool(selected and selected in installed_ids)

        if not service_running:
            status = "not_detected"
            msg = err_msg or "Ollama service not detected."
            hint = (
                "Install Ollama manually and start the local daemon, then pull an approved quantized model in P6.02."
                if not exe_found
                else "Start local Ollama service and add an approved quantized model."
            )
        elif not installed:
            status = "not_detected"
            msg = "Local Ollama daemon is running, but no models are installed yet."
            hint = "Add a local quantized model manually when ready (never downloaded automatically)."
        elif selected and not selected_available:
            status = "misconfigured"
            msg = f"Configured model '{selected}' is not among installed Ollama models."
            hint = f"Choose an installed model ({', '.join(sorted(installed_ids))}) or adjust preferences."
        else:
            status = "available"
            msg = f"Connected cleanly at {base_url} with {len(installed)} installed local model(s)."
            hint = None

        return ProviderStatusResponse(
            provider_id="ollama",
            display_name="Local Ollama",
            status=status,
            enabled=True,
            configured=bool(installed),
            local_only=True,
            endpoint=base_url,
            executable_found=exe_found,
            service_running=service_running,
            selected_model=selected,
            available_models=installed,
            candidate_recommendations=self._candidate_list(installed_ids, running_names),
            free_tier_verified=True,
            last_verified_date="2026-12-02",
            quota_status={"local_hardware": "RTX 3050 6 GB VRAM / ~16 GB RAM"},
            privacy_warning="Local inference only (Ollama MIT runtime; individual model weights have separate licenses). Zero data leaves this PC.",
            status_message=msg,
            action_hint=hint,
            credentials_present=False,
        )

    def list_available_models(self) -> list[ProviderModelInfo]:
        return self.health_check().available_models

    def _resolve_model(self, request: AIGenerationRequest) -> str:
        chosen = (request.model_name or self._preferred_model or "").strip()
        if not chosen:
            installed = self.list_available_models()
            if installed:
                return installed[0].model_id
            raise ProviderExecutionError(
                "No Ollama model is selected or installed locally.",
                error_code="model_not_found",
                status_code=404,
                run_status="provider_unavailable",
            )
        return chosen

    def _call_chat(
        self,
        request: AIGenerationRequest,
        *,
        format_param: Any = None,
    ) -> tuple[str, str, dict[str, Any], int]:
        base_url = self._safe_base_url()
        model = self._resolve_model(request)
        messages = []
        if request.system_instruction:
            messages.append({"role": "system", "content": request.system_instruction})
        messages.append({"role": "user", "content": request.prompt})

        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": request.temperature,
                "num_predict": request.max_output_tokens,
            },
        }
        if format_param is not None:
            body["format"] = format_param

        t0 = time.perf_counter()
        try:
            with self._client(timeout=float(request.timeout_seconds)) as cli:
                resp = cli.post(f"{base_url}/api/chat", json=body)
        except httpx.TimeoutException as exc:
            raise ProviderExecutionError(
                f"Local Ollama timed out after {request.timeout_seconds}s.",
                error_code="timeout",
                status_code=504,
                run_status="failed",
            ) from exc
        except (httpx.ConnectError, OSError) as exc:
            raise ProviderExecutionError(
                f"Local Ollama daemon unreachable at {base_url}.",
                error_code="provider_unavailable",
                status_code=503,
                run_status="provider_unavailable",
            ) from exc

        duration_ms = max(0, int((time.perf_counter() - t0) * 1000))
        if resp.status_code == 404:
            raise ProviderExecutionError(
                f"Ollama model '{model}' was not found locally.",
                error_code="model_not_found",
                status_code=404,
                run_status="provider_unavailable",
            )
        if resp.status_code >= 400:
            err_txt = ""
            try:
                err_txt = str((resp.json() or {}).get("error") or resp.text[:300])
            except Exception:
                err_txt = resp.text[:300]
            if "context" in err_txt.lower() and ("length" in err_txt.lower() or "exceed" in err_txt.lower()):
                raise ProviderExecutionError(
                    f"Ollama prompt exceeded model context limit: {err_txt}",
                    error_code="context_length_exceeded",
                    status_code=400,
                    run_status="failed",
                )
            raise ProviderExecutionError(
                f"Local Ollama failed (HTTP {resp.status_code}): {err_txt}",
                error_code="provider_error",
                status_code=502,
                run_status="failed",
            )

        try:
            data = resp.json()
        except json.JSONDecodeError as exc:
            raise ProviderExecutionError(
                "Local Ollama returned non-JSON HTTP response.",
                error_code="malformed_output",
                status_code=502,
                run_status="failed",
            ) from exc

        msg = data.get("message") if isinstance(data, dict) else None
        content = msg.get("content") if isinstance(msg, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise ProviderExecutionError(
                "Local Ollama returned empty message content.",
                error_code="malformed_output",
                status_code=502,
                run_status="failed",
            )

        usage = {
            "prompt_tokens": int(data.get("prompt_eval_count") or 0),
            "completion_tokens": int(data.get("eval_count") or 0),
            "cost_inr": 0,
        }
        return content, model, usage, duration_ms

    def generate_text(self, request: AIGenerationRequest) -> AIGenerationResponse:
        content, model, usage, ms = self._call_chat(request)
        return AIGenerationResponse(
            provider_id="ollama",
            model_name=model,
            text_output=content,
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
        json_schema = schema.model_json_schema()
        content, model, usage, ms = self._call_chat(request, format_param=json_schema)
        cleaned = content.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            cleaned = "\n".join(lines).strip()
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise ProviderExecutionError(
                f"Ollama structured response is invalid JSON: {exc.msg}",
                error_code="malformed_output",
                status_code=422,
                run_status="failed",
            ) from exc
        if not isinstance(parsed, dict):
            raise ProviderExecutionError(
                "Ollama structured response must be a JSON object.",
                error_code="malformed_output",
                status_code=422,
                run_status="failed",
            )
        try:
            validated = schema(**parsed)
        except ValidationError as exc:
            raise ProviderExecutionError(
                "Ollama JSON response failed Pydantic schema validation.",
                error_code="malformed_output",
                status_code=422,
                run_status="failed",
                details={"errors": exc.errors()},
            ) from exc
        return AIGenerationResponse(
            provider_id="ollama",
            model_name=model,
            text_output=content,
            structured_output=validated.model_dump(),
            token_usage=usage,
            duration_ms=ms,
            is_ai_generated=True,
        )

    def supports_streaming(self) -> bool:
        return True
