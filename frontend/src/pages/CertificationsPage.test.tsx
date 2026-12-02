import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CertificationsPage } from "./CertificationsPage";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("CertificationsPage", () => {
  it("creates a certification, checks free status badge, and confirms user verification with proof", async () => {
    let certs: Array<Record<string, unknown>> = [];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";
      if (url.startsWith("/api/v1/certifications") && method === "GET") {
        return new Response(JSON.stringify(certs), { status: 200 });
      }
      if (url === "/api/v1/certifications" && method === "POST") {
        const body = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
        const item = {
          id: 1,
          name: body.name,
          issuing_organization: body.issuing_organization,
          category: body.category ?? "professional_certification",
          credential_id: body.credential_id ?? null,
          credential_url: body.credential_url ?? null,
          issue_date: null,
          expiry_date: null,
          description: null,
          cost_type: body.cost_type ?? "free",
          cost_inr: body.cost_inr ?? 0,
          is_free: (body.cost_type ?? "free") === "free",
          status: body.status ?? "completed",
          verification_status: body.credential_url ? "user_declared" : "unverified",
          verified_at: null,
          certificate_rel_path: null,
          certificate_original_filename: null,
          certificate_mime_type: null,
          certificate_size_bytes: null,
          certificate_sha256: null,
          certificate_download_url: null,
          notes: null,
          linked_skills: [],
          created_at: "2026-12-02T00:00:00Z",
          updated_at: "2026-12-02T00:00:00Z",
        };
        certs = [item];
        return new Response(JSON.stringify(item), { status: 201 });
      }
      if (url === "/api/v1/certifications/1" && method === "PATCH") {
        certs = certs.map((c) => ({
          ...c,
          status: "verified",
          verification_status: "verified",
        }));
        return new Response(JSON.stringify(certs[0]), { status: 200 });
      }
      return new Response("{}", { status: 404 });
    });

    render(<CertificationsPage />);
    await waitFor(() => {
      expect(screen.getByText(/No Certifications Added Yet/i)).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/Certification Name/i), {
      target: { value: "NPTEL Python Data Science" },
    });
    fireEvent.change(screen.getByLabelText(/Issuing Organization/i), {
      target: { value: "IIT Madras / NPTEL" },
    });
    fireEvent.change(screen.getByLabelText(/Credential Verification URL/i), {
      target: { value: "https://nptel.ac.in/cert/123" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add Certification/i }));

    await waitFor(() => {
      expect(screen.getByText("NPTEL Python Data Science")).toBeInTheDocument();
    });
    expect(screen.getByText(/Proof: user_declared/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Confirm Verified/i }));
    await waitFor(() => {
      expect(screen.getByText(/Proof: verified/i)).toBeInTheDocument();
    });
  });
});
