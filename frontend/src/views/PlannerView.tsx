import { useEffect, useState } from "react";
import { api } from "../api";
import type { Hall, MenuDays, Plan, Profile } from "../types";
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
  const [plan, setPlan] = useState<Plan | null>(null);

  const meals = days.meals[date] ?? [];
  useEffect(() => {
    if (scope !== "day" && !meals.includes(scope)) setScope("day");
  }, [date, meals, scope]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    setPlan(null);
    try {
      setPlan(await api.createPlan(date, scope, text));
      onPlanCreated();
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
            <select value={date} onChange={(e) => setDate(e.target.value)} disabled={loading}>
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
            <select value={scope} onChange={(e) => setScope(e.target.value)} disabled={loading}>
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
            disabled={loading}
          />
        </label>
        <button type="submit" className="primary" disabled={loading || !date}>
          {loading ? "Planning…" : "Build my plan"}
        </button>
      </form>

      {loading && (
        <div className="loading" role="status">
          <div className="spinner" />
          The agent is searching today's menus and checking each draft against your allergens and targets. This
          usually takes 20–60 seconds.
        </div>
      )}
      {error && (
        <div className="error" role="alert">
          {error}
        </div>
      )}
      {plan && <PlanResult plan={plan} halls={halls} />}
    </div>
  );
}
