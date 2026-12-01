import { useEffect, useState } from "react";
import { api } from "../api";
import type { Hall, Plan, PlanListItem } from "../types";
import { usePolledPlan } from "../usePolledPlan";
import { PlanProgress } from "./PlanProgress";
import { PlanResult } from "./PlanResult";

const STATUS_LABEL = {
  running: "Generating…",
  verified: "Verified",
  best_effort: "Closest",
  failed: "No plan",
  error: "Error",
};

export function HistoryView({ halls, refreshKey }: { halls: Hall[]; refreshKey: number }) {
  const [plans, setPlans] = useState<PlanListItem[] | null>(null);
  const [opened, setOpened] = useState<Plan | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [listVersion, setListVersion] = useState(0);
  // Keeps an opened plan live while it's still being built, then refreshes the list's status pill.
  const selected = usePolledPlan(opened, () => setListVersion((v) => v + 1));

  useEffect(() => {
    api.plans().then(setPlans).catch((e) => setError(e.message));
  }, [refreshKey, listVersion]);

  async function open(id: number) {
    setError(null);
    try {
      setOpened(await api.plan(id));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  return (
    <div className="view">
      <h2>Past plans</h2>
      {error && (
        <div className="error" role="alert">
          {error}
        </div>
      )}
      {plans === null && !error && <p className="muted">Loading…</p>}
      {plans?.length === 0 && <p className="notice">No plans yet.</p>}
      <ul className="history">
        {plans?.map((p) => (
          <li key={p.plan_id}>
            <button
              type="button"
              className={selected?.plan_id === p.plan_id ? "active" : ""}
              onClick={() => open(p.plan_id)}
            >
              <span className={`pill pill-${p.status}`}>{STATUS_LABEL[p.status]}</span>
              <span>
                {p.plan_date} · {p.scope === "day" ? "whole day" : p.scope}
              </span>
              <span className="muted">{p.request_text || "no preferences"}</span>
            </button>
          </li>
        ))}
      </ul>
      {selected?.status === "running" && <PlanProgress plan={selected} />}
      {selected?.status === "error" && (
        <div className="error" role="alert">
          {selected.summary ?? "Something went wrong while building this plan."}
        </div>
      )}
      {selected && selected.status !== "running" && selected.status !== "error" && (
        <PlanResult plan={selected} halls={halls} />
      )}
    </div>
  );
}
