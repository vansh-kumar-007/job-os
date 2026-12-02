"""Tests for P6.01 Part 13D & 13E: Gemini Free Tier Provider & PII Privacy Gate Engine."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import httpx
from pydantic import BaseModel
import pytest

from app.core.config import Settings
from app.db import DatabaseManager, apply_migrations
from app.services.agents.privacy_gate import (
    GEMINI_FREE_TERMS_WARNING,
    PrivacyBlockedError,
    create_approval_request,
    inspect_and_sanitize_payload,
    list_privacy_policies,
    mark_approval_decision,
    verify_and_consume_approval,
)
from app.services.agents.providers.base import AIGenerationRequest, ProviderExecutionError
from app.services.agents.providers.gemini import GeminiFreeProvider, validate_free_gemini_model


class _SummaryOut(BaseModel):
    summary: str
    key_points: list[str] = []


def _setup(tmp_path: Path, **env_overrides) -> tuple[DatabaseManager, Settings]:
    settings = Settings(
        _env_file=None,
        jobos_data_dir=tmp_path / "vault_data",
        jobos_env="test",
        **env_overrides,
    )
    settings.sqlite_db_path.parent.mkdir(parents=True, exist_ok=True)
    db = DatabaseManager(settings.sqlite_db_path)
    apply_migrations(db)
    return db, settings


def test_gemini_free_model_allowlist_quota_and_error_modes(tmp_path: Path) -> None:
    # 1. Paid / unverified models strictly rejected
    for paid in ("gemini-4-argon", "gemini-2.5-pro", "imagen-3.0", "veo-2"):
        with pytest.raises(ProviderExecutionError) as exc:
            validate_free_gemini_model(paid)
        assert exc.value.error_code == "paid_or_unverified_model_blocked"
    assert validate_free_gemini_model("gemini-3.5-flash-lite") == "gemini-3.5-flash-lite"

    # 2. Missing key & disabled posture
    db, s_nokey = _setup(tmp_path)
    p_nokey = GeminiFreeProvider(s_nokey, db=db, enabled=True)
    assert p_nokey.health_check().status == "misconfigured"
    with pytest.raises(ProviderExecutionError) as exc:
        p_nokey.generate_text(AIGenerationRequest(task_id="t", prompt="hello"))
    assert exc.value.error_code == "missing_api_key"

    # Key present but disabled by privacy default
    db2, s_withkey = _setup(tmp_path, gemini_api_key="AIzaFakeTestKey999999999999999999")
    p_disabled = GeminiFreeProvider(s_withkey, db=db2, enabled=False)
    h_dis = p_disabled.health_check()
    assert h_dis.status == "disabled"
    assert h_dis.credentials_present is True
    assert "human-reviewed" in (h_dis.privacy_warning or "").lower()

    # 3. Grounding lock check
    _, s_bad_ground = _setup(
        tmp_path,
        gemini_api_key="AIzaFakeTestKey999999999999999999",
        gemini_disable_grounding=False,
    )
    p_ground = GeminiFreeProvider(s_bad_ground, db=db2, enabled=True)
    with pytest.raises(ProviderExecutionError) as g_exc:
        p_ground.generate_text(AIGenerationRequest(task_id="t", prompt="hi"))
    assert g_exc.value.error_code == "billing_protection_blocked"

    # 4. Valid structured call asserts header key, NO url ?key=, NO tools/google_search, NO secret leak
    captured_requests: list[httpx.Request] = []

    def _mock_gemini(req: httpx.Request) -> httpx.Response:
        captured_requests.append(req)
        assert "key=" not in str(req.url)
        assert req.headers.get("x-goog-api-key") == "AIzaFakeTestKey999999999999999999"
        body = json.loads(req.read().decode("utf-8"))
        assert "tools" not in body  # Grounding Search MUST NEVER be sent!
        prompt_text = body["contents"][0]["parts"][0]["text"]
        if "ERR401" in prompt_text:
            return httpx.Response(401, json={"error": {"message": "bad key AIzaFakeTestKey999999999999999999"}})
        if "ERR403" in prompt_text:
            return httpx.Response(403, json={"error": {"message": "forbidden"}})
        if "ERR404" in prompt_text:
            return httpx.Response(404, json={"error": {"message": "not found"}})
        if "ERR429" in prompt_text:
            return httpx.Response(429, json={"error": {"message": "quota exceeded"}})
        if "TIMEOUT" in prompt_text:
            raise httpx.ReadTimeout("timeout")
        if "BADJSON" in prompt_text:
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": "not json"}]}}]},
            )
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": '{"summary":"Public brief","key_points":["A"]}'}]}}],
                "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 8, "totalTokenCount": 20},
            },
        )

    p_ok = GeminiFreeProvider(s_withkey, db=db2, enabled=True, transport=httpx.MockTransport(_mock_gemini))
    res = p_ok.generate_structured(
        AIGenerationRequest(task_id="assistant.public_summary", prompt="Summarize engineering blog"),
        _SummaryOut,
    )
    assert res.structured_output == {"summary": "Public brief", "key_points": ["A"]}
    assert res.token_usage["total_tokens"] == 20
    assert res.token_usage["cost_inr"] == 0

    # Verify DB quota table recorded usage WITHOUT storing API key anywhere!
    conn = sqlite3.connect(db2.db_path)
    qrow = conn.execute("SELECT requests_today, tokens_today FROM agent_provider_quotas;").fetchone()
    assert qrow == (1, 20)
    db_dump = conn.execute("SELECT GROUP_CONCAT(sql) FROM sqlite_master;").fetchone()[0]
    conn.close()
    assert "AIzaFakeTestKey" not in db_dump

    # Error modes & zero secret leakage in error messages
    for prompt, expected_code in (
        ("ERR401", "auth_failed"),
        ("ERR403", "auth_forbidden"),
        ("ERR404", "model_not_found"),
        ("TIMEOUT", "timeout"),
    ):
        with pytest.raises(ProviderExecutionError) as err:
            p_ok.generate_text(AIGenerationRequest(task_id="t", prompt=prompt))
        assert err.value.error_code == expected_code
        assert "AIzaFakeTestKey" not in err.value.message

    with pytest.raises(ProviderExecutionError) as m_err:
        p_ok.generate_structured(AIGenerationRequest(task_id="t", prompt="BADJSON"), _SummaryOut)
    assert m_err.value.error_code == "malformed_output"

    # HTTP 429 triggers quota cooldown cleanly (no retries bypassing quota!)
    calls_before_429 = len(captured_requests)
    with pytest.raises(ProviderExecutionError) as q_err:
        p_ok.generate_text(AIGenerationRequest(task_id="t", prompt="ERR429"))
    assert q_err.value.error_code == "quota_exhausted"
    assert len(captured_requests) == calls_before_429 + 1
    assert p_ok.health_check().status == "quota_exhausted"

    # Subsequent call during cooldown fails immediately before sending HTTP request
    with pytest.raises(ProviderExecutionError) as q_err2:
        p_ok.generate_text(AIGenerationRequest(task_id="t", prompt="should not hit wire"))
    assert q_err2.value.error_code == "quota_exhausted"
    assert len(captured_requests) == calls_before_429 + 1


def test_privacy_gate_pii_redaction_secret_block_uncertainty_and_one_time_approval(tmp_path: Path) -> None:
    db, settings = _setup(tmp_path, gemini_api_key="AIzaConfiguredSecret1234567890")
    assert len(list_privacy_policies()) == 4

    # Seed candidate identity inside SQLite
    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO candidate_profile (id, full_name, email, phone, university, created_at, updated_at)
            VALUES (1, 'Vansh Kumar', 'vansh@private-test.org', '9811122233', 'DTU', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z')
            ON CONFLICT(id) DO UPDATE SET full_name='Vansh Kumar', university='DTU';
            """
        )

    # 1. SECRET data MUST fail even on local Ollama!
    secret_payload = {
        "notes": "My GitHub PAT is ghp_9876543210abcdefghijkl and internal key AIzaConfiguredSecret1234567890",
        "token": "Bearer abcdefghijklmnop",
    }
    prev_sec, has_sec = inspect_and_sanitize_payload(
        task_id="assistant.career_draft",
        task_default_classification="PERSONAL",
        provider="ollama",
        model_name="qwen2.5:3b",
        payload=secret_payload,
        settings=settings,
        db=db,
    )
    assert has_sec is True
    assert prev_sec.allowed is False
    assert prev_sec.privacy_gate_status == "blocked_secret"

    # 2. Uncertain classification (e.g., Aadhaar/Passport) blocks external Gemini send cleanly!
    unc_payload = {"prompt_goal": "Check my Aadhaar card 1234 5678 9012 details"}
    prev_unc, has_sec2 = inspect_and_sanitize_payload(
        task_id="assistant.career_draft",
        task_default_classification="PERSONAL",
        provider="gemini_free",
        model_name="gemini-3.5-flash-lite",
        payload=unc_payload,
        settings=settings,
        db=db,
    )
    assert has_sec2 is False
    assert prev_unc.classification_uncertain is True
    assert prev_unc.privacy_gate_status == "blocked_uncertain"

    # 3. Synthetic PII + Confidential payload against Gemini Free: redacts & requires approval!
    pii_payload = {
        "prompt_goal": "Review application summary for Vansh Kumar at DTU, CGPA 8.4/10, email personal@gmail.com, phone +91 9811122233, pin code 110042, staging http://127.0.0.1:8000/internal",
        "candidate_context": {
            "full_name": "Vansh Kumar",
            "email": "personal@gmail.com",
            "phone": "+91 9811122233",
            "university": "Delhi Technological University",
            "cgpa": "8.4",
            "resume_text": "SECRET FULL RESUME CONTENT DO NOT UPLOAD",
        },
    }
    preview, _ = inspect_and_sanitize_payload(
        task_id="assistant.career_draft",
        task_default_classification="PERSONAL",
        provider="gemini_free",
        model_name="gemini-3.5-flash-lite",
        payload=pii_payload,
        settings=settings,
        db=db,
    )
    assert preview.allowed is False
    assert preview.requires_user_approval is True
    assert preview.privacy_gate_status == "redacted_awaiting_approval"
    assert "human-reviewed" in preview.provider_terms_notice.lower()
    san = preview.sanitized_payload
    assert "personal@gmail.com" not in json.dumps(san)
    assert "9811122233" not in json.dumps(san)
    assert "SECRET FULL RESUME CONTENT" not in json.dumps(san)
    assert san["candidate_context"]["full_name"] == "Candidate A"
    assert san["candidate_context"]["university"] == "[GENERALIZED]"
    assert san["candidate_context"]["cgpa"] == "[REDACTED]"

    # 4. Create approval request -> approve -> verify & consume ONE TIME only!
    apr = create_approval_request(db, preview=preview, task_id="assistant.career_draft")
    decided = mark_approval_decision(db, approval_token=apr.approval_token, approve=True)
    assert decided.status == "approved"

    # Payload tamper invalidates approval cleanly!
    with pytest.raises(PrivacyBlockedError, match="Payload changed"):
        verify_and_consume_approval(
            db,
            approval_token=apr.approval_token,
            task_id="assistant.career_draft",
            provider="gemini_free",
            expected_payload_sha256="0" * 64,
        )

    # Fresh approval passes ONCE, then second reuse fails cleanly (zero blanket consent!)
    apr2 = create_approval_request(db, preview=preview, task_id="assistant.career_draft")
    mark_approval_decision(db, approval_token=apr2.approval_token, approve=True)
    consumed = verify_and_consume_approval(
        db,
        approval_token=apr2.approval_token,
        task_id="assistant.career_draft",
        provider="gemini_free",
        expected_payload_sha256=preview.payload_sha256,
    )
    assert consumed.status == "consumed"

    with pytest.raises(PrivacyBlockedError, match="already been consumed"):
        verify_and_consume_approval(
            db,
            approval_token=apr2.approval_token,
            task_id="assistant.career_draft",
            provider="gemini_free",
            expected_payload_sha256=preview.payload_sha256,
        )
