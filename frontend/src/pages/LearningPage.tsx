import { GraduationCap } from "lucide-react";
import { SkillGapAnalysisSection } from "../components/SkillGapAnalysisSection";

export function LearningPage() {
  return (
    <div className="space-y-6">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <GraduationCap className="h-5 w-5 text-[var(--accent-forest)]" />
          <h1 className="font-serif-heading text-2xl font-semibold text-[var(--text-primary)]">
            Learning Plans &amp; Skill Gap Center
          </h1>
        </div>
        <p className="mt-1 text-sm text-[var(--text-secondary)]">
          Aggregate recurring skill gaps across your target jobs and convert verified gaps into
          reusable learning plans without duplicating study tracks.
        </p>
      </div>

      <SkillGapAnalysisSection />
    </div>
  );
}
