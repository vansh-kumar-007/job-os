import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LatexCompilerStatusPanel } from "./LatexCompilerStatusPanel";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("LatexCompilerStatusPanel", () => {
  it("displays verified E: Tectonic 0.17.0 status, manual bundle prerequisite notice, and runs baseline check", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";
      if (url === "/api/v1/resumes/compiler/status" && method === "GET") {
        return new Response(
          JSON.stringify({
            compiler_kind: "tectonic",
            executable_found: true,
            executable_path: "E:\\JobOS_Tools\\Tectonic\\tectonic.exe",
            executable_sha256: "99ffcf",
            version: "Tectonic 0.17.0",
            fallback_available: false,
            fallback_path: null,
            tectonic_cache_dir: "E:\\JobOS_Cache\\tectonic",
            latex_temp_dir: "E:\\JobOS_Cache\\latex_tmp",
            logs_dir: "D:\\JobOS_Data\\System\\LaTeX",
            bundle_cached: false,
            bundle_cache_bytes: 0,
            c_drive_clean: true,
            poppler_available: true,
            poppler_pdftoppm_path: "E:\\Win_Softwares\\poppler-26.02.0\\Library\\bin\\pdftoppm.exe",
            ready_for_offline_compile: false,
            manual_prerequisite_notice: "Tectonic bundle cache is empty; warm once in PowerShell.",
            checked_at: "2026-12-03T00:00:00Z",
          }),
          { status: 200 },
        );
      }
      if (url.startsWith("/api/v1/resumes/compiler/runs") && method === "GET") {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url === "/api/v1/resumes/compiler/baseline-original" && method === "POST") {
        return new Response(
          JSON.stringify({
            compiler_run: {
              id: 2,
              compiler_kind: "tectonic",
              run_kind: "original_resume_baseline",
              status: "awaiting_original_resume",
              warnings: [],
              created_at: "2026-12-03T00:00:00Z",
            },
            original_resume_found: false,
            original_source_unmodified: true,
            notes: "No original .tex resume has been uploaded to Career Vault yet.",
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({}), { status: 404 });
    });

    render(<LatexCompilerStatusPanel />);
    await screen.findByText("Tectonic 0.17.0");
    expect(screen.getByText(/Manual Setup \/ Cache Warm-Up Required/i)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Test Original Resume/i }));
    await screen.findByText(/No original \.tex resume has been uploaded/i);
  });
});
