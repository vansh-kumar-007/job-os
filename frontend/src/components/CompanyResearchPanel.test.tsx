import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CompanyResearchPanel } from "./CompanyResearchPanel";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("CompanyResearchPanel", () => {
  it("runs research, displays injection warning, confidence badges, citations, and verifies claims", async () => {
    let claims = [
      {
        id: 1,
        company_id: 7,
        source_id: 10,
        research_run_id: 1,
        claim_category: "tech_stack",
        claim_text: "Builds Rust telemetry collectors and FastAPI APIs.",
        evidence_excerpt: "Rust telemetry collectors and FastAPI APIs.",
        source_url: "https://acme.example/",
        source_tier: "tier1_official",
        confidence_level: "Likely",
        verification_status: "auto",
        extracted_by: "deterministic",
        injection_quarantined: true,
        freshness_status: "fresh",
        user_note: null,
        created_at: "2026-12-03T00:00:00Z",
        updated_at: "2026-12-03T00:00:00Z",
      },
    ];
    let hasRun = false;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";
      if (url === "/api/v1/companies/7/research" && method === "GET") {
        return new Response(
          JSON.stringify({
            company_id: 7,
            company_name: "AcmeTelemetry",
            company_slug: "AcmeTelemetry",
            website_url: "https://acme.example",
            careers_url: null,
            brief_md_rel_path: hasRun ? "Companies/AcmeTelemetry/00_Company_Intelligence/research_brief.md" : null,
            confidence_counts: {
              Verified: claims.filter((c) => c.confidence_level === "Verified").length,
              Likely: claims.filter((c) => c.confidence_level === "Likely").length,
              Unverified: 0,
            },
            freshness_counts: hasRun ? { fresh: 1 } : {},
            injection_warnings_total: hasRun ? 1 : 0,
            latest_run: null,
            runs: [],
            sources: hasRun
              ? [
                  {
                    id: 10,
                    company_id: 7,
                    url: "https://acme.example",
                    canonical_url: "https://acme.example/",
                    domain: "acme.example",
                    source_kind: "official_website",
                    source_tier: "tier1_official",
                    fetch_status: "fetched",
                    http_status: 200,
                    content_type: "text/html",
                    page_title: "AcmeTelemetry",
                    content_hash: "abc",
                    content_bytes: 512,
                    quarantined_excerpt: "<untrusted_data>...</untrusted_data>",
                    discovered_links: [],
                    injection_detected: true,
                    injection_signals: ["ignore previous instructions"],
                    freshness_status: "fresh",
                    published_date: null,
                    fetched_at: "2026-12-03T00:00:00Z",
                    last_checked_at: "2026-12-03T00:00:00Z",
                    is_archived: false,
                  },
                ]
              : [],
            claims: hasRun ? claims : [],
            suggested_links: [],
            history: [],
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/companies/7/research/run" && method === "POST") {
        hasRun = true;
        return new Response(
          JSON.stringify({
            id: 1,
            company_id: 7,
            agent_run_id: 15,
            execution_mode: "deterministic",
            status: "succeeded",
            requested_urls: ["https://acme.example"],
            summary_text: "Verified 1 public source for AcmeTelemetry.",
            brief_md_rel_path: "Companies/AcmeTelemetry/00_Company_Intelligence/research_brief.md",
            injection_signals_count: 1,
            sources_attempted: 1,
            sources_succeeded: 1,
            claims_extracted: 1,
            safe_error_summary: null,
            started_at: "2026-12-03T00:00:00Z",
            completed_at: "2026-12-03T00:00:01Z",
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/companies/7/research/claims/1" && method === "PATCH") {
        const patch = JSON.parse(String(init?.body ?? "{}"));
        claims = [{ ...claims[0], ...patch }];
        return new Response(JSON.stringify(claims[0]), { status: 200 });
      }
      return new Response(JSON.stringify({}), { status: 404 });
    });

    render(<CompanyResearchPanel companyId={7} companyName="AcmeTelemetry" />);
    await screen.findByText(/No cited research claims yet/i);

    fireEvent.click(screen.getByRole("button", { name: /Run Company Research/i }));
    await screen.findByText(/Prompt-Injection Firewall Triggered/i);
    expect(screen.getByText(/Builds Rust telemetry collectors and FastAPI APIs/i)).toBeTruthy();
    expect(screen.getAllByText("https://acme.example/").length).toBeGreaterThanOrEqual(2);

    fireEvent.click(screen.getByRole("button", { name: /Verify Claim/i }));
    await waitFor(() => {
      expect(screen.getByText("Verified 1")).toBeTruthy();
    });
  });
});
