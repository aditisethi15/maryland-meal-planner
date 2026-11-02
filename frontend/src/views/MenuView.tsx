import { useEffect, useState } from "react";
import { api } from "../api";
import type { Hall, Menu, MenuDays } from "../types";

const TAG_FILTERS = [
  { tag: "vegan", label: "Vegan" },
  { tag: "vegetarian", label: "Vegetarian" },
  { tag: "halal", label: "Halal-friendly" },
];

function fmt(n: number | null) {
  return n == null ? "—" : Math.round(n).toLocaleString();
}

export function MenuView({ days, halls }: { days: MenuDays; halls: Hall[] }) {
  const [date, setDate] = useState(days.dates[0] ?? "");
  const [hallId, setHallId] = useState(halls[0]?.hall_id ?? 0);
  const [meal, setMeal] = useState(days.meals[date]?.[0] ?? "");
  const [tags, setTags] = useState<string[]>([]);
  const [menu, setMenu] = useState<Menu | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const meals = days.meals[date] ?? [];
  useEffect(() => {
    if (!meals.includes(meal)) setMeal(meals[0] ?? "");
  }, [date, meals, meal]);

  useEffect(() => {
    if (!date || !hallId || !meal) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    api
      .menu(date, hallId, meal, tags)
      .then((m) => !cancelled && setMenu(m))
      .catch((e) => !cancelled && setError(e.message))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [date, hallId, meal, tags]);

  const stations = new Map<string, Menu["items"]>();
  for (const item of menu?.items ?? []) stations.set(item.station, [...(stations.get(item.station) ?? []), item]);

  return (
    <div className="view">
      <h2>Browse menus</h2>
      <div className="row">
        <label>
          Date
          <select value={date} onChange={(e) => setDate(e.target.value)}>
            {days.dates.map((d) => (
              <option key={d}>{d}</option>
            ))}
          </select>
        </label>
        <label>
          Dining hall
          <select value={hallId} onChange={(e) => setHallId(Number(e.target.value))}>
            {halls.map((h) => (
              <option key={h.hall_id} value={h.hall_id}>
                {h.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Meal
          <select value={meal} onChange={(e) => setMeal(e.target.value)}>
            {meals.map((m) => (
              <option key={m}>{m}</option>
            ))}
          </select>
        </label>
      </div>
      <div className="chips">
        {TAG_FILTERS.map(({ tag, label }) => (
          <label key={tag} className={`chip ${tags.includes(tag) ? "on" : ""}`}>
            <input
              type="checkbox"
              checked={tags.includes(tag)}
              onChange={() => setTags((t) => (t.includes(tag) ? t.filter((x) => x !== tag) : [...t, tag]))}
            />
            {label}
          </label>
        ))}
      </div>

      {error && (
        <div className="error" role="alert">
          {error}
        </div>
      )}
      {loading && <p className="muted">Loading menu…</p>}
      {!loading && menu && menu.items.length === 0 && <p className="notice">Nothing matches these filters.</p>}

      {[...stations.entries()].map(([station, items]) => (
        <div className="station" key={station}>
          <h3>{station}</h3>
          <table>
            <thead>
              <tr>
                <th>Item</th>
                <th>Serving</th>
                <th className="num">kcal</th>
                <th className="num">Protein</th>
                <th className="num">Carbs</th>
                <th className="num">Fat</th>
                <th>Allergens</th>
              </tr>
            </thead>
            <tbody>
              {items.map((it) => (
                <tr key={it.rec_num}>
                  <td>
                    {it.name}
                    {it.tags.includes("vegan") && <span className="tag">vegan</span>}
                    {!it.tags.includes("vegan") && it.tags.includes("vegetarian") && (
                      <span className="tag">vegetarian</span>
                    )}
                    {it.tags.includes("halal") && <span className="tag">halal</span>}
                  </td>
                  <td className="muted">{it.serving_size ?? "—"}</td>
                  <td className="num">{fmt(it.calories)}</td>
                  <td className="num">{fmt(it.protein_g)}</td>
                  <td className="num">{fmt(it.carbs_g)}</td>
                  <td className="num">{fmt(it.fat_g)}</td>
                  <td className={it.allergens == null ? "err" : "muted"}>
                    {it.allergens == null
                      ? "unknown"
                      : it.allergens.map((a) => a.replace("_", " ")).join(", ") || "none listed"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </div>
  );
}
