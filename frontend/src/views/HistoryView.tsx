import { useEffect, useState } from "react";
import { api } from "../api";
import type { Hall, Plan, PlanListItem } from "../types";
import { PlanResult } from "./PlanResult";

const STATUS_LABEL = { verified: "Verified", best_effort: "Closest", failed: "No plan" };

export function HistoryView({ halls, refreshKey }: { halls: Hall[]; refreshKey: number }) {
  const [plans, setPlans] = useState<PlanListItem[] | null>(null);
  const [selected, setSelected] = useState<Plan | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.plans().then(setPlans).catch((e) => setError(e.message));
  }, [refreshKey]);

  async function open(id: number) {
    setError(null);
    try {
      setSelected(await api.plan(id));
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
      {selected && <PlanResult plan={selected} halls={halls} />}
    </div>
  );
}
