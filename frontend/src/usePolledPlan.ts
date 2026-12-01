import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import type { Plan } from "./types";

export const POLL_MS = 2000;

/**
 * Keeps a plan up to date while the server is still building it (status "running"),
 * checking every POLL_MS. Calls onDone once when it finishes, whatever the outcome.
 */
export function usePolledPlan(initial: Plan | null, onDone?: (plan: Plan) => void): Plan | null {
  const [plan, setPlan] = useState<Plan | null>(initial);
  const onDoneRef = useRef(onDone);
  onDoneRef.current = onDone;

  useEffect(() => setPlan(initial), [initial]);

  useEffect(() => {
    if (!plan || plan.status !== "running") return;
    let cancelled = false;
    const timer = setTimeout(async () => {
      try {
        const next = await api.plan(plan.plan_id);
        if (cancelled) return;
        setPlan(next);
        if (next.status !== "running") onDoneRef.current?.(next);
      } catch {
        // Network blip: try again on the next tick. (A 401 sends the app back to login.)
        if (!cancelled) setPlan((p) => (p ? { ...p } : p));
      }
    }, POLL_MS);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [plan]);

  return plan;
}
