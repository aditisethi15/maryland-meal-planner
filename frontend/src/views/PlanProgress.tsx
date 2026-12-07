import { useEffect, useState } from "react";
import type { Plan, PlanProgress as Progress } from "../types";

const STEPS = [
  "Read today's menus and your goals",
  "Find dishes that fit your restrictions",
  "Check a draft against your allergens and targets",
  "Verify the final plan",
];

/** Which step (0-3) each stage reported by the server belongs to. */
const STAGE_STEP: Record<Progress["stage"], number> = {
  queued: 0,
  starting: 0,
  searching: 1,
  checking: 2,
  submitting: 3,
  fixing: 3,
  done: 3,
};
const STEP_START = [4, 20, 45, 70];

/**
 * An honest estimate: the step comes from what the agent actually reported, and the bar
 * creeps forward within a step as turns and time pass, but never reaches 100% until the
 * server says the plan is finished.
 */
export function progressPercent(progress: Progress | null | undefined, elapsedSeconds: number): number {
  const step = STAGE_STEP[progress?.stage ?? "queued"] ?? 0;
  const ceiling = step === 3 ? 95 : STEP_START[step + 1] - 2;
  const creep = (progress?.turn ?? 0) * 3 + Math.min(12, elapsedSeconds / 10);
  return Math.round(Math.min(ceiling, STEP_START[step] + creep));
}

function formatElapsed(seconds: number) {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return m ? `${m}:${String(s).padStart(2, "0")}` : `${s}s`;
}

interface Props {
  plan: Pick<Plan, "created_at" | "progress">;
  /** Overrides for other agents that report the same progress stages (group meals). */
  title?: string;
  steps?: string[];
  note?: string;
}

export function PlanProgress({
  plan,
  title = "Building your plan",
  steps = STEPS,
  note = "This usually takes 1–4 minutes. You can leave this page; the plan will show up under History when it's ready.",
}: Props) {
  const started = new Date(plan.created_at).getTime();
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);

  // Clamp: the server and browser clocks can disagree by a few seconds.
  const elapsed = Math.max(0, Math.round((now - started) / 1000));
  const progress = plan.progress;
  const step = STAGE_STEP[progress?.stage ?? "queued"] ?? 0;
  const pct = progressPercent(progress, elapsed);
  const submissions = progress?.submissions ?? 0;

  return (
    <section className="progress-card" aria-label={title}>
      <div className="progress-head">
        <span className="spinner" aria-hidden="true" />
        <div>
          <strong>{title}</strong>
          <p className="progress-message" role="status" aria-live="polite">
            {progress?.message ?? "Starting the planner"}…
          </p>
        </div>
        <span className="progress-elapsed" aria-label="Time elapsed">
          {formatElapsed(elapsed)}
        </span>
      </div>

      <div
        className="progress-track"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct}
        aria-label="Estimated progress"
      >
        <div className="progress-fill" style={{ width: `${pct}%` }} />
      </div>

      <ol className="progress-steps">
        {steps.map((label, i) => (
          <li key={label} className={i < step ? "done" : i === step ? "current" : "todo"}>
            <span className="progress-dot" aria-hidden="true">
              {i < step ? "✓" : i + 1}
            </span>
            {label}
            {i === 3 && submissions > 0 && (
              <span className="muted">
                {" "}
                · draft {submissions} of {progress?.max_submissions ?? 3} checked
              </span>
            )}
          </li>
        ))}
      </ol>

      <p className="muted progress-note">{note}</p>
    </section>
  );
}
