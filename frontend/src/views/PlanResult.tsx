import { useEffect, useState } from "react";
import { api } from "../api";
import type { Hall, Macro, Plan, PlanItem } from "../types";

const STATUS_COPY = {
  verified: { label: "Verified", detail: "Every item, allergen and total was checked against the menu database." },
  best_effort: {
    label: "Closest plan — not verified",
    detail: "The agent could not find a plan that meets every requirement. The gaps are listed below.",
  },
  failed: { label: "No plan", detail: "The agent did not produce a plan." },
  // Normally shown by PlanProgress / an error box instead; here so a stray status can't crash the page.
  running: { label: "Building…", detail: "The plan is still being built." },
  error: { label: "Error", detail: "The AI service failed while building this plan." },
} as const;

const MACROS: { key: Macro; label: string; unit: string }[] = [
  { key: "calories", label: "Calories", unit: "kcal" },
  { key: "protein_g", label: "Protein", unit: "g" },
  { key: "carbs_g", label: "Carbs", unit: "g" },
  { key: "fat_g", label: "Fat", unit: "g" },
];

const MEAL_ORDER = ["Breakfast", "Brunch", "Lunch", "Dinner"];

function groupByMeal(items: PlanItem[]) {
  const groups = new Map<string, PlanItem[]>();
  for (const item of items) groups.set(item.meal, [...(groups.get(item.meal) ?? []), item]);
  return [...groups.entries()].sort(([a], [b]) => MEAL_ORDER.indexOf(a) - MEAL_ORDER.indexOf(b));
}

function fmt(n: number | null | undefined) {
  return n == null ? "—" : Math.round(n).toLocaleString();
}

interface Props {
  plan: Plan;
  halls: Hall[];
  /** Called after the plan is logged as eaten. */
  onLogged?: () => void;
}

export function PlanResult({ plan, halls, onLogged }: Props) {
  const hallName = (id: number) => halls.find((h) => h.hall_id === id)?.name ?? `Hall ${id}`;
  const status = STATUS_COPY[plan.status];
  const flagged = new Set((plan.violations ?? []).map((v) => v.rec_num).filter(Boolean));
  const [logged, setLogged] = useState(Boolean(plan.logged));
  const [logging, setLogging] = useState(false);
  const [logError, setLogError] = useState<string | null>(null);

  useEffect(() => {
    setLogged(Boolean(plan.logged));
    setLogError(null);
  }, [plan.plan_id, plan.logged]);

  async function logPlan() {
    setLogging(true);
    setLogError(null);
    try {
      await api.logPlan(plan.plan_id);
      setLogged(true);
      onLogged?.();
    } catch (e) {
      setLogError(e instanceof Error ? e.message : String(e));
    } finally {
      setLogging(false);
    }
  }

  return (
    <section className="plan" aria-label="Meal plan">
      <div className={`status status-${plan.status}`} role="status">
        <strong>{status.label}</strong>
        <span>{status.detail}</span>
      </div>

      {plan.summary && <p className="summary">{plan.summary}</p>}

      {plan.items.length > 0 && (
        <div className="log-plan">
          {logged ? (
            <span className="success">Logged as eaten on {plan.plan_date}. See the Track tab.</span>
          ) : (
            <button type="button" className="primary" onClick={logPlan} disabled={logging}>
              {logging ? "Logging…" : "I ate this — log it"}
            </button>
          )}
          {logError && (
            <span className="error" role="alert">
              {logError}
            </span>
          )}
        </div>
      )}

      {plan.totals && (
        <div className="totals">
          {MACROS.map(({ key, label, unit }) => {
            const value = plan.totals![key];
            const target = plan.totals!.targets[key];
            const pct = target ? Math.min(100, (value / target) * 100) : 0;
            return (
              <div className="total" key={key}>
                <div className="total-label">{label}</div>
                <div className="total-value">
                  {fmt(value)} <small>{unit}</small>
                </div>
                {target ? (
                  <>
                    <div className="bar">
                      <div className="bar-fill" style={{ width: `${pct}%` }} />
                    </div>
                    <div className="total-target">target {fmt(target)}</div>
                  </>
                ) : (
                  <div className="total-target">no target</div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {plan.violations && plan.violations.length > 0 && (
        <div className="violations">
          <h3>What this plan misses</h3>
          <ul>
            {plan.violations.map((v, i) => (
              <li key={i}>
                <code>{v.code}</code> {v.message}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="meals">
        {groupByMeal(plan.items).map(([meal, items]) => (
          <div className="meal-card" key={meal}>
            <h3>
              {meal} <span className="muted">· {hallName(items[0].hall_id)}</span>
            </h3>
            <table>
              <thead>
                <tr>
                  <th>Item</th>
                  <th className="num">Servings</th>
                  <th className="num">kcal</th>
                  <th className="num">Protein</th>
                </tr>
              </thead>
              <tbody>
                {items.map((it, i) => (
                  <tr key={`${it.rec_num}-${i}`} className={flagged.has(it.rec_num) ? "flagged" : undefined}>
                    <td>{it.name}</td>
                    <td className="num">{it.servings}</td>
                    <td className="num">{fmt(it.calories == null ? null : it.calories * it.servings)}</td>
                    <td className="num">{fmt(it.protein_g == null ? null : it.protein_g * it.servings)} g</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
      </div>

      <details className="how">
        <summary>
          How this plan was built · {plan.trace?.length ?? 0} tool calls, {plan.attempts.length} submission
          {plan.attempts.length === 1 ? "" : "s"}
        </summary>
        {plan.attempts.length > 0 && (
          <ol className="attempts">
            {plan.attempts.map((a) => (
              <li key={a.attempt_no} className={a.passed ? "ok" : "rejected"}>
                Submission {a.attempt_no}: {a.passed ? "passed verification" : "rejected by the verifier"}
                {!a.passed && (
                  <ul>
                    {a.violations.map((v, i) => (
                      <li key={i}>{v.message}</li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ol>
        )}
        <ol className="trace">
          {(plan.trace ?? []).map((t, i) => (
            <li key={i}>
              <code>{t.tool}</code>
              {t.input && <span className="muted"> {JSON.stringify(t.input)}</span>}
              {t.returned != null && <span> → {t.returned} results</span>}
              {t.passed != null && <span> → {t.passed ? "pass" : `${t.violations} violations`}</span>}
              {t.error && t.passed == null && <span className="err"> → error</span>}
            </li>
          ))}
        </ol>
      </details>
    </section>
  );
}
