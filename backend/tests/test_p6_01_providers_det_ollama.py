"""Tests for P6.01 Part 13B & 13C: Deterministic Provider & Local Ollama Provider."""

from __future__ import annotations

from pathlib import Path

import httpx
from pydantic import BaseModel
import pytest

from app.core.config import Settings
from app.db import DatabaseManager, apply_migrations
from app.services.agents.execution_context import ExecutionContext
from app.services.agents.providers.base import AIGenerationRequest, ProviderExecutionError
from app.services.agents.providers.deterministic import DeterministicProvider
from app.services.agents.providers.ollama import OllamaProvider, validate_local_ollama_url
from app.services.agents.registry import TaskRegistry


class _SampleOut(BaseModel):
    summary: str
    score: int


def _setup(tmp_path: Path) -> tuple[DatabaseManager, Settings]:
    settings = Settings(jobos_data_dir=tmp_path / "vault_data", jobos_env="test")
    settings.sqlite_db_path.parent.mkdir(parents=True, exist_ok=True)
    db = DatabaseManager(settings.sqlite_db_path)
    apply_migrations(db)
    return db, settings


def test_deterministic_provider_offline_reproducible_and_no_fake_ai(tmp_path: Path) -> None:
    db, settings = _setup(tmp_path)
    prov = DeterministicProvider()
    assert prov.provider_id() == "deterministic"
    assert prov.supports_streaming() is False
    health = prov.health_check()
    assert health.status == "available"
    assert health.local_only is True

    # Never fabricates natural-language AI prose
    with pytest.raises(ProviderExecutionError) as exc_info:
        prov.generate_text(AIGenerationRequest(task_id="assistant.public_summary", prompt="Write an essay"))
    assert exc_info.value.error_code == "capability_unsupported"

    with pytest.raises(ProviderExecutionError) as exc_info2:
        prov.generate_structured(
            AIGenerationRequest(task_id="assistant.public_summary", prompt="Summarize"),
            _SampleOut,
        )
    assert exc_info2.value.error_code == "capability_unsupported"

    # Real service delegation works completely offline without Ollama or Gemini keys
    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO jobs (
                dedup_fingerprint, title, normalized_title, company_name, normalized_company_name,
                jd_raw_text, jd_parsed_json, import_method, is_active, created_at, updated_at
            ) VALUES (
                'fp1', 'Python Backend Intern', 'python backend intern', 'Acme Labs', 'acmelabs',
                'Requirements:\n- Python\n- FastAPI', '{}', 'manual_paste', 1,
                '2026-12-02T00:00:00Z', '2026-12-02T00:00:00Z'
            );
            """
        )
    reg = TaskRegistry()
    task = reg.get("job_evaluation.score_fit")
    ctx = ExecutionContext(
        db=db,
        vault=None,
        settings=settings,
        run_id=1,
        granted_permissions=frozenset(task.required_permissions),
    )
    req = AIGenerationRequest(task_id=task.task_id, payload={"job_id": 1})
    r1 = prov.generate_structured(req, task.output_schema, handler=task.deterministic_handler, ctx=ctx)
    r2 = prov.generate_structured(req, task.output_schema, handler=task.deterministic_handler, ctx=ctx)
    assert r1.is_ai_generated is False
    assert r1.structured_output["data"]["fit_score"] == r2.structured_output["data"]["fit_score"]
    assert r1.token_usage["cost_inr"] == 0


def test_ollama_endpoint_validation_rejects_non_local_urls() -> None:
    assert validate_local_ollama_url("http://127.0.0.1:11434/") == "http://127.0.0.1:11434"
    assert validate_local_ollama_url("http://localhost:11434") == "http://localhost:11434"
    for bad in (
        "https://api.ollama.com",
        "http://192.168.1.25:11434",
        "http://remote-server.example.com:11434",
        "http://user:pass@127.0.0.1:11434",
        "https://127.0.0.1:11434",
    ):
        with pytest.raises(ProviderExecutionError):
            validate_local_ollama_url(bad)


def test_ollama_provider_mocked_matrix_cases(tmp_path: Path) -> None:
    # 1. Unavailable / ConnectionError
    def _conn_err(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused")

    settings = Settings(jobos_data_dir=tmp_path / "v", jobos_env="test")
    unavail = OllamaProvider(settings, transport=httpx.MockTransport(_conn_err), executable_finder=lambda _: None)
    st = unavail.health_check()
    assert st.status == "not_detected"
    assert st.executable_found is False
    assert st.service_running is False
    assert len(st.candidate_recommendations) >= 3  # Hardware candidates listed without auto-downloading!

    # 2. Running cleanly with zero models installed
    empty_p = OllamaProvider(
        settings,
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"models": []})),
        executable_finder=lambda _: "ollama",
    )
    assert empty_p.health_check().status == "not_detected"
    assert empty_p.list_available_models() == []

    # 3. Available with installed + running model vs missing configured model
    def _tags_ok(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "qwen2.5:3b",
                            "size": 2000000000,
                            "details": {"parameter_size": "3B", "quantization_level": "Q4_K_M"},
                        }
                    ]
                },
            )
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "qwen2.5:3b"}]})
        return httpx.Response(404)

    ok_p = OllamaProvider(
        settings,
        preferred_model="qwen2.5:3b",
        transport=httpx.MockTransport(_tags_ok),
        executable_finder=lambda _: "ollama",
    )
    h_ok = ok_p.health_check()
    assert h_ok.status == "available"
    assert h_ok.service_running is True
    assert h_ok.available_models[0].running is True
    assert "Apache 2.0" in h_ok.available_models[0].license_name

    miss_p = OllamaProvider(
        settings,
        preferred_model="llama3.2:90b",
        transport=httpx.MockTransport(_tags_ok),
        executable_finder=lambda _: "ollama",
    )
    assert miss_p.health_check().status == "misconfigured"

    # 4. Successful structured JSON + plain text generation
    def _gen_ok(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "qwen2.5:3b",
                "message": {"role": "assistant", "content": '{"summary": "Clear summary", "score": 9}'},
                "prompt_eval_count": 42,
                "eval_count": 18,
            },
        )

    gp = OllamaProvider(settings, preferred_model="qwen2.5:3b", transport=httpx.MockTransport(_gen_ok))
    s_res = gp.generate_structured(
        AIGenerationRequest(task_id="assistant.public_summary", prompt="Summarize"), _SampleOut
    )
    assert s_res.structured_output == {"summary": "Clear summary", "score": 9}
    assert s_res.token_usage["prompt_tokens"] == 42

    # 5. Model not found (404), Context length exceeded (400), Malformed output, Timeout
    def _err_cases(req: httpx.Request) -> httpx.Response:
        body = req.read().decode("utf-8")
        if '"missing-model"' in body:
            return httpx.Response(404, json={"error": "model not found"})
        if '"ctx-limit"' in body:
            return httpx.Response(400, json={"error": "context length exceeded"})
        if '"bad-json"' in body:
            return httpx.Response(200, json={"message": {"content": "{broken-json"}})
        if '"wrong-schema"' in body:
            return httpx.Response(200, json={"message": {"content": '{"summary": "no score"}'}} )
        if '"timeout"' in body:
            raise httpx.ReadTimeout("Timed out")
        return httpx.Response(500, json={"error": "internal error"})

    ep = OllamaProvider(settings, preferred_model="qwen2.5:3b", transport=httpx.MockTransport(_err_cases))
    for model, expected_code in (
        ("missing-model", "model_not_found"),
        ("ctx-limit", "context_length_exceeded"),
        ("timeout", "timeout"),
        ("server-err", "provider_error"),
    ):
        with pytest.raises(ProviderExecutionError) as ex:
            ep.generate_text(AIGenerationRequest(task_id="t", model_name=model, prompt="hi"))
        assert ex.value.error_code == expected_code

    for model in ("bad-json", "wrong-schema"):
        with pytest.raises(ProviderExecutionError) as ex:
            ep.generate_structured(AIGenerationRequest(task_id="t", model_name=model, prompt="hi"), _SampleOut)
        assert ex.value.error_code == "malformed_output"
