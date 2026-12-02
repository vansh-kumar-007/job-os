import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SkillsPage } from "./SkillsPage";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("SkillsPage", () => {
  it("supports creating an unverified skill and attaching verified evidence", async () => {
    let skills: Array<Record<string, unknown>> = [];
    let detailMap: Record<number, Record<string, unknown>> = {};

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";

      if (url.startsWith("/api/v1/skills?") || url === "/api/v1/skills") {
        if (method === "GET") {
          return new Response(
            JSON.stringify({
              skills,
              summary: {
                total_skills: skills.length,
                verified_skills: skills.filter((s) => s.verification_state === "verified").length,
                user_declared_skills: skills.filter(
                  (s) => s.verification_state === "user_declared",
                ).length,
                unverified_skills: skills.filter((s) => s.verification_state === "unverified")
                  .length,
                core_skills: skills.filter((s) => Boolean(s.is_core_target_skill)).length,
                categories: Array.from(new Set(skills.map((s) => String(s.category)))),
                level_counts: { L0: 0, L1: 0, L2: 0, L3: skills.length, L4: 0, L5: 0 },
              },
            }),
            { status: 200 },
          );
        }
        if (method === "POST") {
          const payload = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
          const created = {
            id: 1,
            canonical_name: String(payload.display_name).toLowerCase(),
            display_name: payload.display_name,
            category: payload.category,
            proficiency_level: payload.proficiency_level,
            experience_months: payload.experience_months ?? null,
            last_practiced_at: payload.last_practiced_at ?? null,
            is_core_target_skill: Boolean(payload.is_core_target_skill),
            notes: payload.notes ?? null,
            verification_state: "unverified",
            evidence_count: 0,
            verified_evidence_count: 0,
            user_declared_count: 0,
            unverified_count: 0,
            created_at: "2026-12-02T00:00:00Z",
            updated_at: "2026-12-02T00:00:00Z",
            evidence: [],
            history: [
              {
                id: 1,
                skill_id: 1,
                previous_level: null,
                new_level: payload.proficiency_level,
                change_reason: "Initial skill entry",
                changed_at: "2026-12-02T00:00:00Z",
              },
            ],
          };
          skills = [created];
          detailMap[1] = created;
          return new Response(JSON.stringify(created), { status: 201 });
        }
      }

      if (url === "/api/v1/skills/1" && method === "GET") {
        return new Response(JSON.stringify(detailMap[1]), { status: 200 });
      }

      if (url === "/api/v1/skills/1/evidence" && method === "POST") {
        const evPayload = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
        const updatedDetail = {
          ...detailMap[1],
          verification_state: "verified",
          evidence_count: 1,
          verified_evidence_count: 1,
          evidence: [
            {
              id: 10,
              skill_id: 1,
              evidence_type: evPayload.evidence_type,
              title: evPayload.title,
              reference_url_or_path: evPayload.reference_url_or_path,
              source_excerpt: evPayload.source_excerpt,
              verification_status: evPayload.verification_status,
              evidence_date: evPayload.evidence_date ?? null,
              verified_at: "2026-12-02T00:05:00Z",
              created_at: "2026-12-02T00:05:00Z",
              updated_at: "2026-12-02T00:05:00Z",
            },
          ],
        };
        detailMap[1] = updatedDetail;
        skills = [updatedDetail];
        return new Response(JSON.stringify(updatedDetail), { status: 201 });
      }

      return new Response("Not Found", { status: 404 });
    });

    render(<SkillsPage />);

    expect(await screen.findByText(/No skills in your matrix yet/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Add First Skill/i }));
    fireEvent.change(screen.getByPlaceholderText(/FastAPI, PostgreSQL/i), {
      target: { value: "FastAPI" },
    });
    fireEvent.change(screen.getByLabelText(/Proficiency Level/i), {
      target: { value: "L3" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Save Skill$/i }));

    await waitFor(() => {
      expect(screen.getAllByText("FastAPI").length).toBeGreaterThan(0);
    });
    expect(screen.getByText(/No evidence linked yet/i)).toBeInTheDocument();

    // Link verified evidence
    fireEvent.click(screen.getByRole("button", { name: /Link Evidence/i }));
    fireEvent.change(screen.getByLabelText(/^Verification Status$/i), {
      target: { value: "verified" },
    });
    fireEvent.change(screen.getByLabelText(/Evidence Title/i), {
      target: { value: "JOB OS FastAPI API" },
    });
    fireEvent.change(screen.getByLabelText(/Reference URL/i), {
      target: { value: "https://github.com/vansh-kumar-007/job-os" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Attach Evidence/i }));

    await waitFor(() => {
      expect(screen.getByText("JOB OS FastAPI API")).toBeInTheDocument();
    });
  });
});
