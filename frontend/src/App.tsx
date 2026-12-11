import { useCallback, useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { fetchHealth, type HealthResponse } from "./api/system";
import { AppShell } from "./components/AppShell";
import { NAV_ITEMS } from "./navigation";
import { AgentActivityPage } from "./pages/AgentActivityPage";
import { AiAgentsPage } from "./pages/AiAgentsPage";
import { AnalyticsPage } from "./pages/AnalyticsPage";
import { ApplicationsPage } from "./pages/ApplicationsPage";
import { BackupsPage } from "./pages/BackupsPage";
import { CertificationsPage } from "./pages/CertificationsPage";
import { CompaniesPage } from "./pages/CompaniesPage";
import { CompanyResearchPage } from "./pages/CompanyResearchPage";
import { FollowUpsPage } from "./pages/FollowUpsPage";
import { GitHubProjectsPage } from "./pages/GitHubProjectsPage";
import { InterviewsPage } from "./pages/InterviewsPage";
import { JobDetailPage } from "./pages/JobDetailPage";
import { JobDiscoveryPage } from "./pages/JobDiscoveryPage";
import { LearningPage } from "./pages/LearningPage";
import { MarketInsightsPage } from "./pages/MarketInsightsPage";
import { ModuleRoadmapPage } from "./pages/ModuleRoadmapPage";
import { NetworkingPage } from "./pages/NetworkingPage";
import { OverviewPage } from "./pages/OverviewPage";
import { ProfilePage } from "./pages/ProfilePage";
import { ResourcesPage } from "./pages/ResourcesPage";
import { ResumeVaultPage } from "./pages/ResumeVaultPage";
import { SettingsPage } from "./pages/SettingsPage";
import { SkillsPage } from "./pages/SkillsPage";

export function AppContent() {
  const [theme, setTheme] = useState<"light" | "dark">(() => {
    const saved = window.localStorage.getItem("jobos-theme");
    return saved === "dark" ? "dark" : "light";
  });
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthLoading, setHealthLoading] = useState(true);
  const [healthError, setHealthError] = useState<string | null>(null);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    window.localStorage.setItem("jobos-theme", theme);
  }, [theme]);

  const loadHealth = useCallback(async () => {
    setHealthLoading(true);
    setHealthError(null);
    try {
      const data = await fetchHealth();
      setHealth(data);
    } catch (err) {
      setHealth(null);
      setHealthError(
        err instanceof Error ? err.message : "Failed to reach JOB OS backend.",
      );
    } finally {
      setHealthLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadHealth();
  }, [loadHealth]);

  const toggleTheme = () => {
    setTheme((prev) => (prev === "light" ? "dark" : "light"));
  };

  return (
    <AppShell
      theme={theme}
      onToggleTheme={toggleTheme}
      backendHealthy={health ? health.status === "ok" : healthLoading ? null : false}
    >
      <Routes>
        <Route
          path="/"
          element={
            <OverviewPage
              health={health}
              loading={healthLoading}
              error={healthError}
              onRefresh={() => void loadHealth()}
            />
          }
        />
        <Route
          path="/applications"
          element={<ApplicationsPage />}
        />
        <Route
          path="/follow-ups"
          element={<FollowUpsPage />}
        />
        <Route
          path="/companies"
          element={<CompaniesPage />}
        />
        <Route
          path="/interviews"
          element={<InterviewsPage />}
        />
        <Route
          path="/networking"
          element={<NetworkingPage />}
        />
        <Route
          path="/research"
          element={<CompanyResearchPage />}
        />
        <Route
          path="/jobs"
          element={<JobDiscoveryPage />}
        />
        <Route
          path="/jobs/:jobId"
          element={<JobDetailPage />}
        />
        <Route
          path="/profile"
          element={<ProfilePage />}
        />
        <Route
          path="/skills"
          element={<SkillsPage />}
        />
        <Route
          path="/learning"
          element={<LearningPage />}
        />
        <Route
          path="/insights"
          element={<MarketInsightsPage />}
        />
        <Route
          path="/resumes"
          element={<ResumeVaultPage />}
        />
        <Route
          path="/resources"
          element={<ResourcesPage />}
        />
        <Route
          path="/certifications"
          element={<CertificationsPage />}
        />
        <Route
          path="/projects"
          element={<GitHubProjectsPage />}
        />
        <Route
          path="/agents"
          element={<AiAgentsPage />}
        />
        <Route
          path="/activity"
          element={<AgentActivityPage />}
        />
        <Route
          path="/analytics"
          element={<AnalyticsPage />}
        />
        <Route
          path="/settings"
          element={<SettingsPage onThemeSync={(next) => setTheme(next)} />}
        />
        <Route
          path="/backups"
          element={<BackupsPage />}
        />
        {NAV_ITEMS.filter((item) => item.status === "planned").map((item) => (
          <Route
            key={item.id}
            path={item.path}
            element={<ModuleRoadmapPage item={item} />}
          />
        ))}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AppShell>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <AppContent />
    </BrowserRouter>
  );
}

export default App;
