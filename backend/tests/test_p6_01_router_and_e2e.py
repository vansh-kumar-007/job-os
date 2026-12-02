"""Tests for P6.01 Part 13F & 13G: AI Provider Router, API Surface, Full 18-Step E2E & Restart Recovery."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _make_isolated_app(tmp_path: Path, **env_overrides):
    settings = Settings(
        _env_file=None,
        jobos_data_dir=tmp_path / "vault_data",
        jobos_env="test",
        gemini_api_key="AIzaE2EDummyKeyNotUsedForRealBilling123",
        **env_overrides,
    )
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return app, TestClient(app), settings


def test_p6_01_router_policies_fallback_and_cloud_prohibition(tmp_path: Path) -> None:
    app, client, _ = _make_isolated_app(tmp_path)

    # Ollama unreachable, Gemini configured & even enabled -> LOCAL_FIRST MUST NEVER fall back to Gemini!
    ollama_down = httpx.MockTransport(lambda req: (_ for _ in ()).throw(httpx.ConnectError("down")))
    gemini_calls = 0

    def _gem_spy(req: httpx.Request) -> httpx.Response:
        nonlocal gemini_calls
        gemini_calls += 1
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "{}"}]}}]})

    with client:
        app.state.orchestrator.set_mock_transports(
            ollama_transport=ollama_down,
            gemini_transport=httpx.MockTransport(_gem_spy),
        )
        # Paid Gemini model update blocked strictly!
        bad_pref = client.patch(
            "/api/v1/agents/providers/preferences",
            json={"preferred_gemini_model": "gemini-4-argon"},
        )
        assert bad_pref.status_code == 403

        # Even if user turns allow_cloud_gemini=True, LOCAL_FIRST stays strictly local on sensitive task!
        client.patch(
            "/api/v1/agents/providers/preferences",
            json={"allow_cloud_gemini": True},
        )
        r = client.post(
            "/api/v1/agents/runs",
            json={
                "task_id": "assistant.career_draft",
                "execution_policy": "LOCAL_FIRST",
                "payload": {"prompt_goal": "Polish career pitch"},
            },
        )
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "provider_unavailable"
        assert gemini_calls == 0

        # Requesting Gemini explicitly while execution_policy=LOCAL_FIRST also blocks external leak cleanly!
        r_blk = client.post(
            "/api/v1/agents/runs",
            json={
                "task_id": "assistant.career_draft",
                "execution_policy": "LOCAL_FIRST",
                "requested_provider": "gemini_free",
                "payload": {"prompt_goal": "Polish career pitch"},
            },
        )
        assert r_blk.status_code == 200
        assert r_blk.json()["status"] == "blocked_by_privacy"
        assert gemini_calls == 0


def test_p6_01_full_18_step_integrated_e2e_and_restart_recovery(tmp_path: Path) -> None:
    app, client, settings = _make_isolated_app(tmp_path)

    sent_gemini_wire_bodies: list[str] = []
    quota_exhaust_mode = False
    ollama_available_mode = True

    def _mock_ollama(req: httpx.Request) -> httpx.Response:
        if not ollama_available_mode:
            raise httpx.ConnectError("offline")
        if req.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={"models": [{"name": "qwen2.5:3b", "size": 2000000000, "details": {"parameter_size": "3B", "quantization_level": "Q4_K_M"}}]},
            )
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        if req.url.path == "/api/chat":
            return httpx.Response(
                200,
                json={
                    "model": "qwen2.5:3b",
                    "message": {
                        "role": "assistant",
                        "content": json.dumps(
                            {
                                "summary": "Local Ollama summarized content safely",
                                "key_points": ["Offline execution"],
                                "caveats": [],
                            }
                        ),
                    },
                    "prompt_eval_count": 30,
                    "eval_count": 15,
                },
            )
        return httpx.Response(404)

    def _mock_gemini(req: httpx.Request) -> httpx.Response:
        raw_body = req.read().decode("utf-8")
        sent_gemini_wire_bodies.append(raw_body)
        if quota_exhaust_mode:
            return httpx.Response(429, json={"error": {"message": "Quota exceeded"}})
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "summary": "Redacted cloud draft completed cleanly",
                                            "key_points": ["Uses generalized academic info"],
                                            "caveats": ["Approved sanitized subset only"],
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ],
                "usageMetadata": {"promptTokenCount": 25, "candidatesTokenCount": 14, "totalTokenCount": 39},
            },
        )

    with client:
        app.state.orchestrator.set_mock_transports(
            ollama_transport=httpx.MockTransport(_mock_ollama),
            gemini_transport=httpx.MockTransport(_mock_gemini),
        )

        # 1. Seed a real job + verify Task Registry + run deterministic workflow via Orchestrator
        job = client.post(
            "/api/v1/jobs",
            json={
                "title": "Backend Platform Intern",
                "company_name": "Kestrel Systems",
                "jd_raw_text": "Requirements:\n- Python\n- FastAPI\n",
                "extracted_skills": ["Python", "FastAPI"],
            },
        ).json()
        tasks_resp = client.get("/api/v1/agents/tasks")
        assert tasks_resp.status_code == 200
        tasks_map = {t["task_id"]: t for t in tasks_resp.json()}
        assert tasks_map["job_evaluation.score_fit"]["implemented"] is True
        assert tasks_map["company_research.gather_public_brief"]["implemented"] is False

        det_run = client.post(
            "/api/v1/agents/runs",
            json={
                "task_id": "job_evaluation.score_fit",
                "execution_policy": "DETERMINISTIC_ONLY",
                "payload": {"job_id": job["id"]},
                "idempotency_key": "e2e-fit-1",
            },
        )
        assert det_run.status_code == 200, det_run.text
        det_data = det_run.json()
        assert det_data["status"] == "succeeded"
        assert det_data["provider"] == "deterministic"
        assert det_data["result_payload"]["referenced_job_ids"] == [job["id"]]

        # Idempotency returns exact same run cleanly!
        det_dup = client.post(
            "/api/v1/agents/runs",
            json={
                "task_id": "job_evaluation.score_fit",
                "execution_policy": "DETERMINISTIC_ONLY",
                "payload": {"job_id": job["id"]},
                "idempotency_key": "e2e-fit-1",
            },
        )
        assert det_dup.json()["id"] == det_data["id"]

        # 2. Local Ollama test + task execution
        ol_test = client.post("/api/v1/agents/providers/ollama/test")
        assert ol_test.status_code == 200 and ol_test.json()["success"] is True

        ol_run = client.post(
            "/api/v1/agents/runs",
            json={
                "task_id": "assistant.public_summary",
                "execution_policy": "LOCAL_FIRST",
                "payload": {
                    "topic": "Engineering Architecture",
                    "public_text": "Kestrel builds distributed Python FastAPI services using SQLite WAL.",
                },
            },
        )
        assert ol_run.status_code == 200
        assert ol_run.json()["status"] == "succeeded"
        assert ol_run.json()["provider"] == "ollama"

        # 3. Opt in to Gemini Free + inspect PII Privacy Preview
        pref_upd = client.patch(
            "/api/v1/agents/providers/preferences",
            json={"allow_cloud_gemini": True, "preferred_gemini_model": "gemini-3.5-flash-lite"},
        )
        assert pref_upd.status_code == 200
        gem_test = client.post("/api/v1/agents/providers/gemini_free/test")
        assert gem_test.status_code == 200 and gem_test.json()["success"] is True

        pii_payload = {
            "prompt_goal": "Prepare brief intro for Vansh Kumar from DTU, email secret.me@gmail.com, phone +91 9811122233",
            "candidate_context": {
                "full_name": "Vansh Kumar",
                "email": "secret.me@gmail.com",
                "phone": "+91 9811122233",
                "university": "DTU",
                "cgpa": "8.7",
                "resume_text": "FULL CONFIDENTIAL LATEX SOURCE",
            },
        }
        prev = client.post(
            "/api/v1/agents/privacy/preview",
            json={"task_id": "assistant.career_draft", "provider": "gemini_free", "payload": pii_payload},
        )
        assert prev.status_code == 200
        pdata = prev.json()
        assert pdata["requires_user_approval"] is True
        assert "human-reviewed" in pdata["provider_terms_notice"].lower()
        assert "secret.me@gmail.com" not in json.dumps(pdata["sanitized_payload"])
        preview_token = pdata["approval_token"]

        # 4. Attempt Gemini run WITHOUT approval -> pauses at awaiting_approval BEFORE touching Gemini wire!
        wire_count_before = len(sent_gemini_wire_bodies)
        paused = client.post(
            "/api/v1/agents/runs",
            json={
                "task_id": "assistant.career_draft",
                "execution_policy": "CLOUD_WITH_EXPLICIT_APPROVAL",
                "requested_provider": "gemini_free",
                "payload": pii_payload,
            },
        )
        assert paused.status_code == 200, paused.text
        paused_data = paused.json()
        assert paused_data["status"] == "awaiting_approval"
        assert len(sent_gemini_wire_bodies) == wire_count_before
        paused_token = paused_data["pending_approval"]["approval_token"]

        # Also prove SECRET input is blocked cleanly before approval/execution
        sec_run = client.post(
            "/api/v1/agents/runs",
            json={
                "task_id": "assistant.career_draft",
                "execution_policy": "CLOUD_WITH_EXPLICIT_APPROVAL",
                "requested_provider": "gemini_free",
                "payload": {"prompt_goal": "Use ghp_1234567890abcdefghijklmnop"},
            },
        )
        assert sec_run.json()["status"] == "blocked_by_privacy"
        assert sec_run.json()["privacy_gate_status"] == "blocked_secret"

        # 5. Approve paused request ONCE -> verifies Gemini sent ONLY redacted content!
        approved_res = client.post(
            f"/api/v1/agents/runs/{paused_data['id']}/approve",
            json={"approval_token": paused_token, "confirm_external_data_warning": True},
        )
        assert approved_res.status_code == 200, approved_res.text
        adata = approved_res.json()
        assert adata["status"] == "succeeded"
        assert adata["provider"] == "gemini_free"
        assert len(sent_gemini_wire_bodies) == wire_count_before + 1
        transmitted = sent_gemini_wire_bodies[-1]
        assert "secret.me@gmail.com" not in transmitted
        assert "9811122233" not in transmitted
        assert "FULL CONFIDENTIAL LATEX SOURCE" not in transmitted
        assert "Candidate A" in transmitted

        # 6. Tampered/changed payload using an APPROVED token MUST fail cleanly (invalidated approval!)
        from app.services.agents.privacy_gate import mark_approval_decision

        mark_approval_decision(app.state.db, approval_token=preview_token, approve=True)
        tampered = client.post(
            "/api/v1/agents/runs",
            json={
                "task_id": "assistant.career_draft",
                "execution_policy": "CLOUD_WITH_EXPLICIT_APPROVAL",
                "requested_provider": "gemini_free",
                "approval_token": preview_token,
                "payload": {
                    **pii_payload,
                    "prompt_goal": "MODIFIED GOAL AFTER PREVIEW",
                },
            },
        )
        assert tampered.status_code == 200
        assert tampered.json()["status"] == "blocked_by_privacy"

        # 7. Reject workflow check
        paused2 = client.post(
            "/api/v1/agents/runs",
            json={
                "task_id": "assistant.career_draft",
                "execution_policy": "CLOUD_WITH_EXPLICIT_APPROVAL",
                "requested_provider": "gemini_free",
                "payload": pii_payload,
            },
        ).json()
        rej = client.post(
            f"/api/v1/agents/runs/{paused2['id']}/reject",
            json={"reason": "Prefer offline"},
        )
        assert rej.status_code == 200 and rej.json()["status"] == "cancelled"

        # 8. Quota exhausted (429) on Gemini -> falls back to local Ollama cleanly (zero paid retries!)
        quota_exhaust_mode = True
        fb_run = client.post(
            "/api/v1/agents/runs",
            json={
                "task_id": "assistant.public_summary",
                "execution_policy": "CLOUD_WITH_EXPLICIT_APPROVAL",
                "requested_provider": "gemini_free",
                "payload": {"topic": "Tech Stack", "public_text": "Public microservices post without personal data."},
            },
        ).json()
        # public_summary has PUBLIC classification -> passes privacy gate -> hits 429 -> falls back to local Ollama!
        assert fb_run["status"] == "succeeded"
        assert fb_run["provider"] == "ollama"
        fb_events = [e["event_type"] for e in fb_run["events"]]
        assert "provider_fallback_attempted" in fb_events

        # 9. Verify ledger filtering & insert stale `running` run cleanly to test restart crash recovery!
        assert len(client.get("/api/v1/agents/runs?status=succeeded").json()) >= 3
        with app.state.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO agent_runs (
                    task_id, agent_name, task_category, requested_operation, execution_policy,
                    execution_mode, status, data_classification, created_at, updated_at
                ) VALUES (
                    'assistant.public_summary', 'CentralOrchestrator', 'company_research', 'Crashed run',
                    'LOCAL_FIRST', 'async', 'running', 'PUBLIC', '2026-12-02T00:00:00Z', '2026-12-02T00:00:00Z'
                );
                """
            )
            crashed_id = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])

    # 10. Simulate full backend restart on the SAME isolated JOBOS_DATA_DIR!
    app_restarted = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    with TestClient(app_restarted) as c2:
        crashed_after = c2.get(f"/api/v1/agents/runs/{crashed_id}").json()
        assert crashed_after["status"] == "interrupted"
        assert crashed_after["error_code"] == "PROCESS_INTERRUPTED"
        # Prior history persisted cleanly across restarts!
        assert len(c2.get("/api/v1/agents/runs").json()) >= 7
        # Database integrity & zero FK violations & zero raw API keys anywhere in DB
        conn = sqlite3.connect(settings.sqlite_db_path)
        assert conn.execute("PRAGMA integrity_check;").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check;").fetchall() == []
        dump = "\n".join(str(r) for r in conn.execute("SELECT result_payload_json, safe_error_summary FROM agent_runs;").fetchall())
        conn.close()
        assert "AIzaE2EDummyKey" not in dump
