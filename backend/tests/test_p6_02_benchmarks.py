"""Tests for P6.02: RTX 3050 Local Ollama Hardware Benchmark Harness, API & Orchestrator Integration."""

from __future__ import annotations

import json
from pathlib import Path
import threading

from fastapi.testclient import TestClient
import httpx

from app.core.config import Settings
from app.db import DatabaseManager, apply_migrations
from app.main import create_app
from app.schemas.benchmarks import BenchmarkRunCreateRequest
from app.services.agents.benchmark_service import (
    BENCHMARK_PROMPTS,
    GpuTelemetrySnapshot,
    SystemMemorySnapshot,
    get_overall_measured_recommendations,
    probe_hardware_and_ollama,
    request_benchmark_cancel,
    run_ollama_benchmark,
)
from app.services.vault import WorkspaceVaultManager


def _setup_direct(tmp_path: Path) -> tuple[DatabaseManager, WorkspaceVaultManager, Settings]:
    settings = Settings(
        _env_file=None,
        jobos_data_dir=tmp_path / "vault_data",
        jobos_env="test",
    )
    settings.sqlite_db_path.parent.mkdir(parents=True, exist_ok=True)
    db = DatabaseManager(settings.sqlite_db_path)
    apply_migrations(db)
    vault = WorkspaceVaultManager(settings.jobos_data_dir)
    vault.initialize_workspace()
    return db, vault, settings


def _make_app(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        jobos_data_dir=tmp_path / "vault_data",
        jobos_env="test",
    )
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return app, TestClient(app), settings


def _healthy_gpu() -> GpuTelemetrySnapshot:
    return GpuTelemetrySnapshot(
        gpu_available=True,
        gpu_name="NVIDIA GeForce RTX 3050 6GB Laptop GPU",
        gpu_driver_version="610.88",
        vram_total_mb=6144.0,
        vram_free_mb=5500.0,
        vram_used_mb=644.0,
        gpu_utilization_pct=22.0,
    )


def _no_gpu() -> GpuTelemetrySnapshot:
    return GpuTelemetrySnapshot(False, None, None, None, None, None, None)


def _healthy_mem() -> SystemMemorySnapshot:
    return SystemMemorySnapshot(ram_total_gb=15.71, ram_available_gb=6.2)


def _healthy_disk(_settings: Settings) -> dict[str, float]:
    return {"C:\\": 5.06, "D:\\": 75.85, "E:\\": 66.85, "data_dir": 75.85, "models_dir": 66.85}


def _valid_category_json(prompt_text: str) -> str:
    if '"concept"' in prompt_text or "SQLite Write-Ahead Logging" in prompt_text:
        return json.dumps(
            {
                "concept": "SQLite WAL",
                "explanation": "Write-Ahead Logging allows concurrent read transactions alongside one write transaction via WAL files.",
                "tradeoffs": ["Extra WAL/SHM files", "Needs periodic checkpoint"],
            }
        )
    if '"key_offerings"' in prompt_text:
        return json.dumps(
            {
                "summary": "Northwind Grid Labs builds local edge telemetry software for renewable microgrids.",
                "key_offerings": ["Time-series telemetry SDKs", "Predictive local dashboards"],
            }
        )
    if '"required_skills"' in prompt_text:
        return json.dumps(
            {
                "required_skills": ["Python", "FastAPI", "SQL"],
                "preferred_skills": ["Docker", "pytest"],
                "experience": "0-1 years",
                "education": "B.Tech CS/IT",
                "responsibilities": ["Build REST endpoints", "Write unit tests"],
            }
        )
    if '"tags"' in prompt_text and '"priority"' in prompt_text:
        return json.dumps(
            {
                "title": "Harden FastAPI SQLite health endpoint validation",
                "tags": ["fastapi", "sqlite", "api"],
                "priority": 1,
                "confidence": "high",
            }
        )
    return json.dumps(
        {
            "answer": "Service B is fastest (45ms), finishing 2x / 45ms ahead of Service C.",
            "steps": ["Compare 120ms, 45ms, and 90ms", "Select minimum 45ms (Service B)"],
        }
    )


def _build_ollama_mock(
    *,
    installed_models: list[str],
    call_log: list[dict] | None = None,
    per_model_overrides: dict[str, dict] | None = None,
) -> httpx.MockTransport:
    overrides = per_model_overrides or {}

    def _handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        body = json.loads(request.content.decode("utf-8")) if request.content else {}
        if call_log is not None:
            call_log.append({"method": request.method, "path": path, "body": body})

        # Strictly ensure zero auto-download endpoints!
        if path in {"/api/pull", "/api/create", "/api/delete"}:
            raise AssertionError(f"Prohibited mutation endpoint called: {path}")

        if path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": m,
                            "size": 2_000_000_000,
                            "details": {"parameter_size": "3B", "quantization_level": "Q4_K_M"},
                        }
                        for m in installed_models
                    ]
                },
            )
        if path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        if path == "/api/show":
            model_name = body.get("name") or ""
            return httpx.Response(
                200,
                json={
                    "details": {"family": "qwen2" if "qwen" in model_name else "gemma3"},
                    "model_info": {"qwen2.context_length": 32768},
                },
            )
        if path == "/api/chat":
            model_name = str(body.get("model") or "")
            if body.get("keep_alive") == 0 and body.get("messages") == []:
                return httpx.Response(200, json={"done": True})
            cfg = overrides.get(model_name, {})
            if cfg.get("missing"):
                return httpx.Response(404, json={"error": "model not found"})
            if cfg.get("timeout"):
                raise httpx.ReadTimeout("Simulated inference timeout", request=request)
            if cfg.get("http_error"):
                return httpx.Response(500, json={"error": "internal failure"})
            prompt = str((body.get("messages") or [{}])[0].get("content") or "")
            if cfg.get("malformed"):
                return httpx.Response(
                    200,
                    json={
                        "message": {"role": "assistant", "content": "NOT_JSON {{{"},
                        "load_duration": 100_000_000,
                        "prompt_eval_count": 20,
                        "prompt_eval_duration": 100_000_000,
                        "eval_count": 10,
                        "eval_duration": 200_000_000,
                        "total_duration": 400_000_000,
                    },
                )
            if cfg.get("zero_metrics"):
                return httpx.Response(
                    200,
                    json={
                        "message": {"role": "assistant", "content": _valid_category_json(prompt)},
                        "load_duration": 0,
                        "prompt_eval_count": 0,
                        "prompt_eval_duration": 0,
                        "eval_count": 0,
                        "eval_duration": 0,
                        "total_duration": 0,
                    },
                )
            eval_dur_ns = int(cfg.get("eval_duration_ns", 500_000_000))  # 0.5s -> 80 tok/s for 40 tok
            return httpx.Response(
                200,
                json={
                    "message": {"role": "assistant", "content": _valid_category_json(prompt)},
                    "load_duration": 150_000_000,
                    "prompt_eval_count": 25,
                    "prompt_eval_duration": 125_000_000,
                    "eval_count": 40,
                    "eval_duration": eval_dur_ns,
                    "total_duration": 150_000_000 + 125_000_000 + eval_dur_ns,
                },
            )
        return httpx.Response(404)

    return httpx.MockTransport(_handler)


def test_probe_when_ollama_missing_reports_clean_prerequisite_and_zero_fake_metrics(tmp_path: Path) -> None:
    db, vault, settings = _setup_direct(tmp_path)
    down_transport = httpx.MockTransport(lambda req: (_ for _ in ()).throw(httpx.ConnectError("Connection refused")))

    probe = probe_hardware_and_ollama(
        db,
        settings,
        ollama_transport=down_transport,
        executable_finder=lambda _cmd: None,
        gpu_reader=_healthy_gpu,
        mem_reader=_healthy_mem,
        disk_reader=_healthy_disk,
    )
    assert probe.ollama_executable_found is False
    assert probe.ollama_service_running is False
    assert probe.ollama_status_label == "Ollama not installed"
    assert probe.prerequisite_notice and "Manual prerequisite" in probe.prerequisite_notice
    assert probe.installed_models == []
    assert len(probe.candidate_recommendations) >= 3
    assert all(not c.installed and not c.benchmarked for c in probe.candidate_recommendations)

    # Attempting to run benchmark records clean refusal/unavailable row (zero fake speeds!)
    res = run_ollama_benchmark(
        db,
        vault,
        settings,
        ollama_transport=down_transport,
        executable_finder=lambda _cmd: None,
        gpu_reader=_healthy_gpu,
        mem_reader=_healthy_mem,
        disk_reader=_healthy_disk,
    )
    assert res.status == "ollama_unavailable"
    assert res.error_code == "OLLAMA_UNAVAILABLE"
    assert res.results == []
    assert res.comparison == []
    assert all(r.recommendation_basis == "no_benchmarked_models" for r in res.recommendations)


def test_probe_and_run_when_ollama_running_with_zero_models(tmp_path: Path) -> None:
    db, vault, settings = _setup_direct(tmp_path)
    calls: list[dict] = []
    mock_tx = _build_ollama_mock(installed_models=[], call_log=calls)

    probe = probe_hardware_and_ollama(
        db,
        settings,
        ollama_transport=mock_tx,
        executable_finder=lambda _cmd: "C:\\Ollama\\ollama.exe",
        gpu_reader=_healthy_gpu,
        mem_reader=_healthy_mem,
        disk_reader=_healthy_disk,
    )
    assert probe.ollama_service_running is True
    assert probe.ollama_status_label == "Ollama running (no local models installed)"

    run = run_ollama_benchmark(
        db,
        vault,
        settings,
        ollama_transport=mock_tx,
        executable_finder=lambda _cmd: "C:\\Ollama\\ollama.exe",
        gpu_reader=_healthy_gpu,
        mem_reader=_healthy_mem,
        disk_reader=_healthy_disk,
    )
    assert run.status == "ollama_unavailable"
    assert run.error_code == "NO_MODELS_INSTALLED"
    assert not any(c["path"] in {"/api/pull", "/api/create"} for c in calls)


def test_single_and_multi_model_benchmark_telemetry_unload_and_pii_safety(tmp_path: Path) -> None:
    db, vault, settings = _setup_direct(tmp_path)
    calls: list[dict] = []
    mock_tx = _build_ollama_mock(
        installed_models=["qwen2.5:3b", "gemma3:4b"],
        call_log=calls,
        per_model_overrides={
            "qwen2.5:3b": {"eval_duration_ns": 400_000_000},  # 100 tok/s
            "gemma3:4b": {"eval_duration_ns": 1_000_000_000},  # 40 tok/s
        },
    )

    run = run_ollama_benchmark(
        db,
        vault,
        settings,
        BenchmarkRunCreateRequest(
            models=["qwen2.5:3b", "gemma3:4b"],
            categories=["basic_reasoning", "structured_json"],
            repetitions=2,
            warmup_enabled=True,
        ),
        ollama_transport=mock_tx,
        executable_finder=lambda _cmd: "C:\\Ollama\\ollama.exe",
        gpu_reader=_healthy_gpu,
        mem_reader=_healthy_mem,
        disk_reader=_healthy_disk,
    )
    assert run.status == "succeeded"
    assert run.report_rel_path is not None
    report_path = settings.jobos_data_dir / run.report_rel_path
    assert report_path.exists()
    report_text = report_path.read_text(encoding="utf-8")
    # Confirm synthetic-only prompts & zero candidate PII in saved report
    assert "Vansh" not in report_text
    assert "resume" not in report_text.lower() or "non-sensitive" not in report_text.lower()

    # 2 models x (1 warmup + 2 categories x 2 reps = 5 trials) = 10 rows total
    assert len(run.results) == 10
    warmup_rows = [r for r in run.results if r.is_warmup]
    measured_rows = [r for r in run.results if not r.is_warmup]
    assert len(warmup_rows) == 2
    assert len(measured_rows) == 8

    # Check comparison excludes warmups cleanly and reports measured speeds
    assert len(run.comparison) == 2
    qwen_cmp = next(c for c in run.comparison if c.model_name == "qwen2.5:3b")
    gemma_cmp = next(c for c in run.comparison if c.model_name == "gemma3:4b")
    assert qwen_cmp.measured_runs_count == 4
    assert qwen_cmp.median_gen_tok_s == 100.0
    assert gemma_cmp.median_gen_tok_s == 40.0
    assert qwen_cmp.peak_vram_mb == 644.0
    assert qwen_cmp.json_validity_pct == 100.0

    # Verify keep_alive=0 unload happened between models!
    unload_calls = [
        c
        for c in calls
        if c["path"] == "/api/chat" and c["body"].get("keep_alive") == 0 and c["body"].get("messages") == []
    ]
    assert [c["body"]["model"] for c in unload_calls] == ["qwen2.5:3b", "gemma3:4b"]

    # Recommendations favor measured faster & valid qwen2.5:3b where tested, and stay honest for untested roles
    by_role = {r.task_role: r for r in run.recommendations}
    assert by_role["jd_analysis"].recommendation_basis == "measured_benchmark"
    assert by_role["jd_analysis"].recommended_model == "qwen2.5:3b"
    assert by_role["general_reasoning"].recommended_model == "qwen2.5:3b"
    assert by_role["company_research"].recommendation_basis == "no_benchmarked_models"
    assert by_role["company_research"].recommended_model is None


def test_missing_model_timeout_malformed_zero_metrics_and_no_gpu(tmp_path: Path) -> None:
    db, vault, settings = _setup_direct(tmp_path)
    mock_tx = _build_ollama_mock(
        installed_models=["qwen2.5:3b"],
        per_model_overrides={
            "missing:7b": {"missing": True},
            "slow:7b": {"timeout": True},
            "broken:3b": {"malformed": True},
            "zerometrics:1b": {"zero_metrics": True},
        },
    )

    # 1. Partial failures still run cleanly and record real errors/timeouts/malformed statuses
    run = run_ollama_benchmark(
        db,
        vault,
        settings,
        BenchmarkRunCreateRequest(
            models=["missing:7b", "slow:7b", "broken:3b", "zerometrics:1b", "qwen2.5:3b"],
            categories=["structured_json"],
            repetitions=1,
            warmup_enabled=False,
            timeout_seconds=5,
        ),
        ollama_transport=mock_tx,
        executable_finder=lambda _cmd: "C:\\Ollama\\ollama.exe",
        gpu_reader=_no_gpu,
        mem_reader=_healthy_mem,
        disk_reader=_healthy_disk,
    )
    assert run.status == "succeeded"  # qwen2.5:3b passed
    assert run.hardware is not None and run.hardware.gpu_available is False

    by_model = {r.model_name: r for r in run.results}
    assert by_model["missing:7b"].status == "failed"
    assert "not found locally" in (by_model["missing:7b"].error_message or "")
    assert by_model["slow:7b"].status == "timeout"
    assert by_model["broken:3b"].status == "malformed_output"
    assert by_model["broken:3b"].json_valid is False
    assert by_model["zerometrics:1b"].raw_metrics_available is False
    assert by_model["zerometrics:1b"].gen_tokens_per_sec is None  # NEVER fabricated!
    assert by_model["qwen2.5:3b"].vram_peak_mb is None  # Graceful no-GPU handling
    assert by_model["qwen2.5:3b"].status == "passed"

    # 2. All-failing run marks run itself as 'failed' honestly
    all_fail = run_ollama_benchmark(
        db,
        vault,
        settings,
        BenchmarkRunCreateRequest(
            models=["slow:7b"],
            categories=["basic_reasoning"],
            repetitions=1,
            warmup_enabled=False,
        ),
        ollama_transport=mock_tx,
        executable_finder=lambda _cmd: "C:\\Ollama\\ollama.exe",
        gpu_reader=_no_gpu,
        mem_reader=_healthy_mem,
        disk_reader=_healthy_disk,
    )
    assert all_fail.status == "failed"
    assert "failed or timed out" in (all_fail.safe_error_summary or "")


def test_preflight_refuses_insufficient_ram_and_insufficient_disk(tmp_path: Path) -> None:
    db, vault, settings = _setup_direct(tmp_path)
    calls: list[dict] = []
    mock_tx = _build_ollama_mock(installed_models=["qwen2.5:3b"], call_log=calls)

    low_ram_run = run_ollama_benchmark(
        db,
        vault,
        settings,
        BenchmarkRunCreateRequest(min_free_ram_gb=1.0),
        ollama_transport=mock_tx,
        executable_finder=lambda _cmd: "C:\\Ollama\\ollama.exe",
        gpu_reader=_healthy_gpu,
        mem_reader=lambda: SystemMemorySnapshot(ram_total_gb=15.71, ram_available_gb=0.3),
        disk_reader=_healthy_disk,
    )
    assert low_ram_run.status == "refused_insufficient_resources"
    assert low_ram_run.error_code == "INSUFFICIENT_RAM"

    low_disk_run = run_ollama_benchmark(
        db,
        vault,
        settings,
        BenchmarkRunCreateRequest(min_free_disk_gb=0.5),
        ollama_transport=mock_tx,
        executable_finder=lambda _cmd: "C:\\Ollama\\ollama.exe",
        gpu_reader=_healthy_gpu,
        mem_reader=_healthy_mem,
        disk_reader=lambda _s: {"data_dir": 0.0, "models_dir": 0.0},
    )
    assert low_disk_run.status == "refused_insufficient_resources"
    assert low_disk_run.error_code == "INSUFFICIENT_DISK"
    assert not any(c["path"] == "/api/chat" for c in calls)


def test_cooperative_cancellation_and_historical_preservation(tmp_path: Path) -> None:
    db, vault, settings = _setup_direct(tmp_path)
    run_holder: dict[str, int] = {}

    def _cancelling_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "m1:3b"}, {"name": "m2:3b"}]})
        if path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        if path == "/api/show":
            return httpx.Response(200, json={"details": {"family": "qwen2"}})
        if path == "/api/chat":
            body = json.loads(request.content.decode("utf-8"))
            if body.get("keep_alive") == 0:
                return httpx.Response(200, json={"done": True})
            # Signal cancel during the first model's trial!
            with db.connection() as conn:
                row = conn.execute("SELECT id FROM ollama_benchmark_runs ORDER BY id DESC LIMIT 1;").fetchone()
                if row:
                    run_holder["id"] = int(row["id"])
                    request_benchmark_cancel(db, int(row["id"]))
            return httpx.Response(
                200,
                json={
                    "message": {"content": _valid_category_json("")},
                    "eval_count": 10,
                    "eval_duration": 100_000_000,
                    "total_duration": 200_000_000,
                },
            )
        return httpx.Response(404)

    tx = httpx.MockTransport(_cancelling_handler)
    res = run_ollama_benchmark(
        db,
        vault,
        settings,
        BenchmarkRunCreateRequest(models=["m1:3b", "m2:3b"], categories=["basic_reasoning"], repetitions=2, warmup_enabled=False),
        ollama_transport=tx,
        executable_finder=lambda _cmd: "C:\\Ollama\\ollama.exe",
        gpu_reader=_healthy_gpu,
        mem_reader=_healthy_mem,
        disk_reader=_healthy_disk,
    )
    assert res.status == "cancelled"
    # Second model m2:3b was skipped because run cancelled after first trial
    assert all(r.model_name == "m1:3b" for r in res.results)


def test_api_endpoints_and_orchestrator_ledger_link(tmp_path: Path) -> None:
    app, client, _settings = _make_app(tmp_path)
    calls: list[dict] = []
    mock_tx = _build_ollama_mock(installed_models=["qwen2.5:3b"], call_log=calls)

    with client:
        app.state.orchestrator.set_mock_transports(ollama_transport=mock_tx)

        # Before running anything -> recommendations report honest lack of data
        recs0 = client.get("/api/v1/agents/benchmarks/recommendations")
        assert recs0.status_code == 200
        assert all(r["recommendation_basis"] == "no_benchmarked_models" for r in recs0.json())

        hw = client.get("/api/v1/agents/benchmarks/hardware")
        assert hw.status_code == 200
        assert hw.json()["ollama_service_running"] is True
        assert len(hw.json()["installed_models"]) == 1

        # Trigger benchmark run via API -> routes cleanly through Central Orchestrator
        run_resp = client.post(
            "/api/v1/agents/benchmarks/run",
            json={
                "models": ["qwen2.5:3b"],
                "categories": ["basic_reasoning", "jd_understanding"],
                "repetitions": 1,
                "warmup_enabled": False,
                "min_free_ram_gb": 0.1,
                "min_free_disk_gb": 0.05,
            },
        )
        assert run_resp.status_code == 200
        run_data = run_resp.json()
        assert run_data["status"] == "succeeded"
        assert run_data["agent_run_id"] is not None

        # Verify agent_runs ledger row exists for this benchmark!
        ledger = client.get(f"/api/v1/agents/runs/{run_data['agent_run_id']}")
        assert ledger.status_code == 200
        assert ledger.json()["task_id"] == "ollama_benchmark.run_model_benchmark"
        assert ledger.json()["status"] == "succeeded"

        # Historical list & overall recommendations reflect persisted measurements
        hist = client.get("/api/v1/agents/benchmarks/runs")
        assert hist.status_code == 200
        assert len(hist.json()) == 1

        recs1 = client.get("/api/v1/agents/benchmarks/recommendations")
        assert recs1.status_code == 200
        by_role = {r["task_role"]: r for r in recs1.json()}
        assert by_role["jd_analysis"]["recommended_model"] == "qwen2.5:3b"
        assert by_role["general_reasoning"]["recommended_model"] == "qwen2.5:3b"
        assert by_role["company_research"]["recommendation_basis"] == "no_benchmarked_models"
        # Confirm synthetic prompt catalog has at least 5 categories
        assert len(BENCHMARK_PROMPTS) == 5
