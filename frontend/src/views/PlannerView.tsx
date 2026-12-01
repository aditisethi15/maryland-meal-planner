import { useEffect, useState } from "react";
import { api } from "../api";
import type { Hall, MenuDays, Plan, Profile } from "../types";
import { usePolledPlan } from "../usePolledPlan";
import { PlanProgress } from "./PlanProgress";
import { PlanResult } from "./PlanResult";

const EXAMPLES = [
  "High protein, nothing spicy. I'm at South Campus for lunch.",
  "Vegetarian-friendly dinner at Yahentamitsi, lighter breakfast.",
];

interface Props {
  days: MenuDays;
  halls: Hall[];
  profile: Profile | null;
  onPlanCreated: () => void;
  goToProfile: () => void;
}

export function PlannerView({ days, halls, profile, onPlanCreated, goToProfile }: Props) {
  const [date, setDate] = useState(days.dates[0] ?? "");
  const [scope, setScope] = useState("day");
  const [text, setText] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // The plan as returned by POST (status "running"); usePolledPlan keeps it updated until it finishes.
  const [started, setStarted] = useState<Plan | null>(null);
  const plan = usePolledPlan(started, onPlanCreated);
  const busy = loading || plan?.status === "running";

  const meals = days.meals[date] ?? [];
  useEffect(() => {
    if (scope !== "day" && !meals.includes(scope)) setScope("day");
  }, [date, meals, scope]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    setStarted(null);
    try {
      setStarted(await api.createPlan(date, scope, text));
      onPlanCreated(); // History shows it as "Generating…" right away
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  if (days.dates.length === 0) {
    return <p className="notice">No menus are loaded yet. Run the seed script to load a menu snapshot.</p>;
  }

  return (
    <div className="view">
      <h2>Plan my meals</h2>
      {profile && (
        <p className="muted">
          Planning for {profile.calorie_target ?? "?"} kcal and {profile.protein_target ?? "?"} g protein
          {profile.restrictions.length > 0 && <> · avoiding {profile.restrictions.join(", ")}</>} ·{" "}
          <button type="button" className="link" onClick={goToProfile}>
            edit profile
          </button>
        </p>
      )}

      <form onSubmit={submit} className="planner-form">
        <div className="row">
          <label>
            Date
            <select value={date} onChange={(e) => setDate(e.target.value)} disabled={busy}>
              {days.dates.map((d) => (
                <option key={d} value={d}>
                  {new Date(`${d}T12:00:00`).toLocaleDateString(undefined, {
                    weekday: "short",
                    month: "short",
                    day: "numeric",
                  })}
                </option>
              ))}
            </select>
          </label>
          <label>
            Plan
            <select value={scope} onChange={(e) => setScope(e.target.value)} disabled={busy}>
              <option value="day">Whole day ({meals.join(", ")})</option>
              {meals.map((m) => (
                <option key={m} value={m}>
                  {m} only
                </option>
              ))}
            </select>
          </label>
        </div>
        <label>
          Preferences (optional)
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            maxLength={1000}
            rows={3}
            placeholder={EXAMPLES[0]}
            disabled={busy}
          />
        </label>
        <button type="submit" className="primary" disabled={busy || !date}>
          {busy ? "Planning…" : "Build my plan"}
        </button>
      </form>

      {loading && (
        <div className="loading" role="status">
          <div className="spinner" />
          Starting the planner…
        </div>
      )}
      {error && (
        <div className="error" role="alert">
          {error}
        </div>
      )}
      {plan?.status === "running" && <PlanProgress plan={plan} />}
      {plan?.status === "error" && (
        <div className="error" role="alert">
          {plan.summary ?? "Something went wrong while building the plan."}
        </div>
      )}
      {plan && plan.status !== "running" && plan.status !== "error" && <PlanResult plan={plan} halls={halls} />}
    </div>
  );
}
