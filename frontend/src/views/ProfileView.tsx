import { useEffect, useState } from "react";
import { api } from "../api";
import type { Profile, Restriction } from "../types";

type NumField = "calorie_target" | "protein_target" | "carb_target" | "fat_target";

const FIELDS: { key: NumField; label: string; unit: string }[] = [
  { key: "calorie_target", label: "Calories", unit: "kcal/day" },
  { key: "protein_target", label: "Protein", unit: "g/day" },
  { key: "carb_target", label: "Carbs (optional)", unit: "g/day" },
  { key: "fat_target", label: "Fat (optional)", unit: "g/day" },
];

export function ProfileView({ profile, onSaved }: { profile: Profile; onSaved: (p: Profile) => void }) {
  const [form, setForm] = useState(profile);
  const [restrictions, setRestrictions] = useState<Restriction[]>([]);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  useEffect(() => {
    api.restrictions().then(setRestrictions).catch((e) => setMessage({ kind: "error", text: e.message }));
  }, []);

  function toggle(code: string) {
    setForm((f) => ({
      ...f,
      restrictions: f.restrictions.includes(code)
        ? f.restrictions.filter((c) => c !== code)
        : [...f.restrictions, code],
    }));
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setMessage(null);
    try {
      const { user_id: _id, email: _email, ...body } = form;
      const saved = await api.updateMe(body);
      setForm(saved);
      onSaved(saved);
      setMessage({ kind: "ok", text: "Saved." });
    } catch (err) {
      setMessage({ kind: "error", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setSaving(false);
    }
  }

  const groups = [
    { title: "Allergens", items: restrictions.filter((r) => r.type === "allergen") },
    { title: "Diet", items: restrictions.filter((r) => r.type === "diet") },
  ];

  return (
    <form className="view" onSubmit={save}>
      <h2>Goals & restrictions</h2>
      <label>
        Name
        <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
      </label>
      <div className="row">
        {FIELDS.map(({ key, label, unit }) => (
          <label key={key}>
            {label}
            <input
              type="number"
              min={0}
              value={form[key] ?? ""}
              onChange={(e) => setForm({ ...form, [key]: e.target.value === "" ? null : Number(e.target.value) })}
            />
            <small className="muted">{unit}</small>
          </label>
        ))}
      </div>
      {groups.map(({ title, items }) => (
        <fieldset key={title}>
          <legend>{title}</legend>
          <div className="chips">
            {items.map((r) => (
              <label key={r.code} className={`chip ${form.restrictions.includes(r.code) ? "on" : ""}`}>
                <input
                  type="checkbox"
                  checked={form.restrictions.includes(r.code)}
                  onChange={() => toggle(r.code)}
                />
                {r.name}
              </label>
            ))}
          </div>
        </fieldset>
      ))}
      <p className="muted">
        Items whose allergen information is missing are treated as unsafe whenever you have an allergen selected.
      </p>
      <button type="submit" className="primary" disabled={saving}>
        {saving ? "Saving…" : "Save"}
      </button>
      {message && (
        <div className={message.kind === "ok" ? "success" : "error"} role="status">
          {message.text}
        </div>
      )}
    </form>
  );
}
