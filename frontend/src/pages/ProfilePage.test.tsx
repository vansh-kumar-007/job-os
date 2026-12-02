import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProfilePage } from "./ProfilePage";

const INITIAL_BUNDLE = {
  profile: {
    is_initialized: false,
    full_name: "",
    email: null,
    phone: null,
    linkedin_url: null,
    github_url: null,
    portfolio_url: null,
    current_city: null,
    preferred_locations: [],
    relocation_preference: "unspecified",
    target_roles: [],
    career_interests: [],
    preferred_employment_types: [],
    availability: null,
    career_summary: null,
    preferred_industries: [],
    graduation_year: null,
    degree: null,
    branch: null,
    university: null,
    cgpa: null,
    cgpa_scale: 10,
    active_backlogs: null,
    work_authorization: null,
    created_at: null,
    updated_at: null,
  },
  education: [],
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe("ProfilePage", () => {
  it("supports onboarding save and adding education record", async () => {
    let saved = false;
    let eduList: unknown[] = [];

    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/profile") && (!init?.method || init.method === "GET")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              profile: {
                ...INITIAL_BUNDLE.profile,
                is_initialized: saved,
                full_name: saved ? "Vansh Kumar" : "",
                university: saved ? "DTU" : null,
              },
              education: eduList,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (url.endsWith("/profile") && init?.method === "PUT") {
        saved = true;
        return Promise.resolve(
          new Response(
            JSON.stringify({
              profile: {
                ...INITIAL_BUNDLE.profile,
                is_initialized: true,
                full_name: "Vansh Kumar",
                university: "DTU",
              },
              education: eduList,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (url.endsWith("/profile/education") && init?.method === "POST") {
        const rec = {
          id: 1,
          profile_id: 1,
          institution: "Delhi Technological University",
          degree: "B.Tech",
          branch: "Civil Engineering",
          start_year: 2023,
          end_year: 2027,
          status: "current",
          score_type: "cgpa",
          score_value: 8.4,
          score_scale: 10,
          notes: null,
          created_at: "2026-12-02T00:00:00Z",
          updated_at: "2026-12-02T00:00:00Z",
        };
        eduList = [rec];
        return Promise.resolve(
          new Response(JSON.stringify(rec), {
            status: 201,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      return Promise.resolve(new Response("{}", { status: 404 }));
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<ProfilePage />);
    await waitFor(() => {
      expect(screen.getByText("Onboarding Needed")).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/Full Name/i), {
      target: { value: "Vansh Kumar" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save Profile/i }));

    await waitFor(() => {
      expect(screen.getByText("Candidate profile saved to SQLite Career Vault.")).toBeInTheDocument();
    });
    expect(screen.getByText("Profile Saved")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Add Education/i }));
    fireEvent.change(screen.getByLabelText(/Institution/i), {
      target: { value: "Delhi Technological University" },
    });
    fireEvent.change(screen.getByLabelText(/^Degree \*/i), {
      target: { value: "B.Tech" },
    });
    fireEvent.change(screen.getByLabelText(/Start Year/i), {
      target: { value: "2023" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save Education/i }));

    await waitFor(() => {
      expect(screen.getByText(/Delhi Technological University/)).toBeInTheDocument();
    });
  });
});
