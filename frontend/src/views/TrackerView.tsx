import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import type { DayProgress, Favorite, LogMeal, Macro, MealLog, WeekProgress } from "../types";

export const LOG_MEALS: LogMeal[] = ["Breakfast", "Brunch", "Lunch", "Dinner", "Snack"];

const MACROS: { key: Macro; label: string; unit: string }[] = [
  { key: "calories", label: "Calories", unit: "kcal" },
  { key: "protein_g", label: "Protein", unit: "g" },
  { key: "carbs_g", label: "Carbs", unit: "g" },
  { key: "fat_g", label: "Fat", unit: "g" },
];

/** Today as YYYY-MM-DD in the viewer's time zone. */
export function today(): string {
  return new Date().toLocaleDateString("en-CA");
}

function fmt(n: number | null | undefined) {
  return n == null ? "—" : Math.round(n).toLocaleString();
}

function weekday(iso: string) {
  return new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
}

export function ProgressBars({ progress }: { progress: DayProgress }) {
  return (
    <div className="totals" aria-label="Progress toward targets">
      {MACROS.map(({ key, label, unit }) => {
        const value = progress.totals[key];
        const target = progress.targets[key];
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
                  <div className={`bar-fill ${value > target * 1.1 ? "over" : ""}`} style={{ width: `${pct}%` }} />
                </div>
                <div className="total-target">
                  {value <= target ? `${fmt(target - value)} ${unit} left` : `${fmt(value - target)} ${unit} over`} ·
                  target {fmt(target)}
                </div>
              </>
            ) : (
              <div className="total-target">no target set</div>
            )}
          </div>
        );
      })}
    </div>
  );
}

export function TrackerView({ refreshKey }: { refreshKey: number }) {
  const [date, setDate] = useState(today);
  const [progress, setProgress] = useState<DayProgress | null>(null);
  const [week, setWeek] = useState<WeekProgress | null>(null);
  const [logs, setLogs] = useState<MealLog[] | null>(null);
  const [favorites, setFavorites] = useState<Favorite[] | null>(null);
  const [favMeal, setFavMeal] = useState<LogMeal>("Lunch");
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!date) return;
    setError(null);
    try {
      const [p, w, l, f] = await Promise.all([
        api.progress(date),
        api.weekProgress(date),
        api.logs(date),
        api.favorites(),
      ]);
      setProgress(p);
      setWeek(w);
      setLogs(l);
      setFavorites(f);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [date]);

  useEffect(() => {
    load();
  }, [load, refreshKey]);

  async function remove(log: MealLog) {
    if (!window.confirm(`Remove ${log.meal} (${log.items.length} item${log.items.length === 1 ? "" : "s"})?`)) return;
    try {
      await api.deleteLog(log.log_id);
      setMessage(`Removed ${log.meal}.`);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  async function logFavorite(fav: Favorite) {
    try {
      await api.createLog(date, favMeal, [{ rec_num: fav.rec_num, servings: 1 }]);
      setMessage(`Logged 1 serving of ${fav.name} to ${favMeal} on ${date}.`);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  async function unfavorite(fav: Favorite) {
    try {
      await api.removeFavorite(fav.rec_num);
      setFavorites((f) => f?.filter((x) => x.rec_num !== fav.rec_num) ?? null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  return (
    <div className="view">
      <h2>Track what you ate</h2>
      <div className="row">
        <label>
          Date
          <input type="date" value={date} onChange={(e) => setDate(e.target.value)} required />
        </label>
      </div>

      {error && (
        <div className="error" role="alert">
          {error}
        </div>
      )}
      {message && (
        <div className="success" role="status">
          {message}
        </div>
      )}
      {!progress && !error && <p className="muted">Loading…</p>}

      {progress && (
        <section aria-label="Today's progress">
          <h3>{weekday(date)}</h3>
          <ProgressBars progress={progress} />
          {progress.unknown_items.length > 0 && (
            <p className="notice">
              Not counted (no nutrition data): {progress.unknown_items.join(", ")}.
            </p>
          )}
        </section>
      )}

      {logs && (
        <section aria-label="Logged meals">
          <h3>Logged meals</h3>
          {logs.length === 0 && (
            <p className="muted">
              Nothing logged for this day. Log a plan from the Plan tab, or log items from Menus or your favorites
              below.
            </p>
          )}
          <div className="meals">
            {logs.map((log) => (
              <div className="meal-card" key={log.log_id}>
                <h3>
                  {log.meal}
                  {log.plan_id != null && <span className="muted"> · from plan #{log.plan_id}</span>}
                  <button type="button" className="link remove" onClick={() => remove(log)}>
                    Remove
                  </button>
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
                    {log.items.map((it) => (
                      <tr key={it.rec_num}>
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
        </section>
      )}

      {week && (
        <section aria-label="Last 7 days">
          <h3>Last 7 days</h3>
          <p className="muted">
            {week.days_logged === 0
              ? "No days logged this week."
              : `Average over ${week.days_logged} logged day${week.days_logged === 1 ? "" : "s"}: ${fmt(
                  week.average.calories,
                )} kcal, ${fmt(week.average.protein_g)} g protein.`}
          </p>
          <table className="week">
            <thead>
              <tr>
                <th>Day</th>
                <th className="num">kcal</th>
                <th className="num">Protein</th>
                <th>Meals logged</th>
              </tr>
            </thead>
            <tbody>
              {week.days.map((d) => {
                const target = week.targets.calories;
                const hit = target != null && d.logged_meals.length > 0 && Math.abs(d.totals.calories - target) <= target * 0.1;
                return (
                  <tr key={d.date} className={d.date === date ? "current" : undefined}>
                    <td>
                      <button type="button" className="link" onClick={() => setDate(d.date)}>
                        {weekday(d.date)}
                      </button>
                    </td>
                    <td className="num">
                      {d.logged_meals.length ? fmt(d.totals.calories) : "—"}
                      {hit && <span className="tag">on target</span>}
                    </td>
                    <td className="num">{d.logged_meals.length ? `${fmt(d.totals.protein_g)} g` : "—"}</td>
                    <td className="muted">{d.logged_meals.join(", ") || "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </section>
      )}

      {favorites && (
        <section aria-label="Favorites">
          <h3>Favorites</h3>
          {favorites.length === 0 ? (
            <p className="muted">Star items in the Menus tab. The planner tries to include them when they fit.</p>
          ) : (
            <>
              <div className="row">
                <label>
                  Log favorites to
                  <select value={favMeal} onChange={(e) => setFavMeal(e.target.value as LogMeal)}>
                    {LOG_MEALS.map((m) => (
                      <option key={m}>{m}</option>
                    ))}
                  </select>
                </label>
              </div>
              <ul className="favorites">
                {favorites.map((f) => (
                  <li key={f.rec_num}>
                    <span>
                      {f.name}{" "}
                      <span className="muted">
                        · {fmt(f.calories)} kcal · {fmt(f.protein_g)} g protein
                      </span>
                    </span>
                    <span className="actions">
                      <button type="button" className="link" onClick={() => logFavorite(f)}>
                        Log 1 serving
                      </button>
                      <button type="button" className="link" onClick={() => unfavorite(f)} aria-label={`Unstar ${f.name}`}>
                        Unstar
                      </button>
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
      )}
    </div>
  );
}
