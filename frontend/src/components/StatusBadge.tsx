type BadgeTone = "forest" | "sage" | "earth" | "charcoal";

const TONE_CLASSES: Record<BadgeTone, string> = {
  forest: "bg-[#354C3C]/15 text-[#354C3C] border-[#354C3C]/35",
  sage: "bg-[#879078]/20 text-[var(--text-primary)] border-[#879078]/45",
  earth: "bg-[#754B39]/15 text-[#754B39] border-[#754B39]/35",
  charcoal: "bg-[#292D28]/15 text-[var(--text-primary)] border-[#292D28]/30",
};

interface StatusBadgeProps {
  label: string;
  tone?: BadgeTone;
}

export function StatusBadge({ label, tone = "sage" }: StatusBadgeProps) {
  return (
    <span
      className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium tracking-wide ${TONE_CLASSES[tone]}`}
    >
      {label}
    </span>
  );
}
