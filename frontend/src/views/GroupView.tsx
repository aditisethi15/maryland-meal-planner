import { useEffect, useState } from "react";
import { api } from "../api";
import type {
  GroupListItem,
  GroupMeal,
  GroupMemberDraft,
  MenuDays,
  Profile,
  Restriction,
} from "../types";
import { GroupFeed } from "./GroupFeed";
import { PlanProgress } from "./PlanProgress";

const MAX_MEMBERS = 8;
const POLL_MS = 2000;

const STEPS = [
  "Read the menus and everyone's restrictions",
  "Find a hall where everyone has choices",
  "Check each plate against its owner's allergens and diet",
  "Verify the group plan",
];

const STATUS_COPY: Record<string, { label: string; detail: string }> = {
  verified: {
    label: "Verified",
    detail: "Every plate was checked against that person's allergens and diet.",
  },
  best_effort: {
    label: "Closest plan — not verified",
    detail:
      "No hall worked for everyone on every check. The problems are listed below.",
  },
  failed: { label: "No plan", detail: "The agent did not produce a plan." },
  error: { label: "Error", detail: "The AI service failed while planning." },
  running: { label: "Planning…", detail: "" },
};

const emptyMember = (): GroupMemberDraft => ({
  name: "",
  restrictions: [],
  preferences: "",
});

function fmt(n: number | null | undefined) {
  return n == null ? "—" : Math.round(n).toLocaleString();
}

function dayLabel(d: string) {
  return new Date(`${d}T12:00:00`).toLocaleDateString(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
}

function MemberEditor({
  index,
  member,
  restrictions,
  disabled,
  onChange,
  onRemove,
}: {
  index: number;
  member: GroupMemberDraft;
  restrictions: Restriction[];
  disabled: boolean;
  onChange: (m: GroupMemberDraft) => void;
  onRemove?: () => void;
}) {
  const toggle = (code: string) =>
    onChange({
      ...member,
      restrictions: member.restrictions.includes(code)
        ? member.restrictions.filter((c) => c !== code)
        : [...member.restrictions, code],
    });

  return (
    <fieldset className="member-card" disabled={disabled}>
      <legend>Person {index + 1}</legend>
      <div className="member-head">
        <label>
          Name
          <input
            value={member.name}
            onChange={(e) => onChange({ ...member, name: e.target.value })}
            maxLength={60}
            required
            aria-label={`Person ${index + 1} name`}
          />
        </label>
        {onRemove && (
          <button type="button" className="link" onClick={onRemove}>
            Remove
          </button>
        )}
      </div>
      {(["allergen", "diet"] as const).map((type) => (
        <div key={type} className="restriction-group">
          <span className="restriction-heading" aria-hidden="true">
            {type === "allergen" ? "Allergies (avoid)" : "Diet"}
          </span>
          <div
            className="chips"
            role="group"
            aria-label={`Person ${index + 1} ${type === "allergen" ? "allergens" : "diet"}`}
          >
            {restrictions
              .filter((r) => r.type === type)
              .map((r) => (
                <label
                  key={r.code}
                  className={`chip ${member.restrictions.includes(r.code) ? "on" : ""}`}
                >
                  <input
                    type="checkbox"
                    checked={member.restrictions.includes(r.code)}
                    onChange={() => toggle(r.code)}
                  />
                  {r.name}
                </label>
              ))}
          </div>
        </div>
      ))}
      <label>
        Preferences
        <textarea
          value={member.preferences}
          onChange={(e) => onChange({ ...member, preferences: e.target.value })}
          maxLength={500}
          rows={2}
          placeholder="e.g. high protein, loves pasta, nothing spicy"
          aria-label={`Person ${index + 1} preferences`}
        />
      </label>
    </fieldset>
  );
}

const DIET_TAGS = ["vegan", "vegetarian", "halal"];

/** "Vegetarian · avoids dairy, tree nuts": diets by name, allergens as things to avoid. */
export function describeRestrictions(
  codes: string[],
  restrictions: Restriction[],
): string {
  const byCode = new Map(restrictions.map((r) => [r.code, r]));
  const pretty = (c: string) => byCode.get(c)?.name ?? c.replace(/_/g, " ");
  const diets = codes.filter((c) => byCode.get(c)?.type === "diet").map(pretty);
  const allergens = codes
    .filter((c) => byCode.get(c)?.type !== "diet")
    .map((c) => pretty(c).toLowerCase());
  return [
    ...diets,
    ...(allergens.length ? [`avoids ${allergens.join(", ")}`] : []),
  ].join(" · ");
}

function GroupResult({
  group,
  restrictions,
}: {
  group: GroupMeal;
  restrictions: Restriction[];
}) {
  const status = STATUS_COPY[group.status] ?? STATUS_COPY.failed;
  const name = (id: number) =>
    group.members.find((m) => m.member_id === id)?.name ?? `Member ${id}`;
  const flagged = new Set(
    (group.violations ?? []).map((v) => `${v.member_id}:${v.rec_num}`),
  );

  return (
    <section className="plan" aria-label="Group meal plan">
      <div className={`status status-${group.status}`} role="status">
        <strong>{status.label}</strong>
        <span>{status.detail}</span>
      </div>

      {group.hall_name && (
        <p className="group-hall">
          Meet at <strong>{group.hall_name}</strong> for{" "}
          {group.meal.toLowerCase()} · {dayLabel(group.meal_date)}
        </p>
      )}
      {group.summary && <p className="summary">{group.summary}</p>}

      {group.violations && group.violations.length > 0 && (
        <div className="violations">
          <h3>What this plan misses</h3>
          <ul>
            {group.violations.map((v, i) => (
              <li key={i}>
                <code>{v.code}</code> {v.message}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="plates">
        {group.plates.map((plate) => {
          const member = group.members.find(
            (m) => m.member_id === plate.member_id,
          );
          return (
            <div className="meal-card" key={plate.member_id}>
              <h3>{name(plate.member_id)}</h3>
              {member && member.restrictions.length > 0 && (
                <p className="muted plate-restrictions">
                  {describeRestrictions(member.restrictions, restrictions)}
                </p>
              )}
              <table>
                <thead>
                  <tr>
                    <th>Item</th>
                    <th className="num">Srv</th>
                    <th className="num">kcal</th>
                    <th className="num">Protein</th>
                  </tr>
                </thead>
                <tbody>
                  {plate.items.map((it, i) => (
                    <tr
                      key={`${it.rec_num}-${i}`}
                      className={
                        flagged.has(`${plate.member_id}:${it.rec_num}`)
                          ? "flagged"
                          : undefined
                      }
                    >
                      <td>
                        {it.name}
                        {(it.tags ?? [])
                          .filter((t) => DIET_TAGS.includes(t))
                          .map((t) => (
                            <span key={t} className="tag">
                              {t}
                            </span>
                          ))}
                      </td>
                      <td className="num">{it.servings}</td>
                      <td className="num">
                        {fmt(
                          it.calories == null
                            ? null
                            : it.calories * it.servings,
                        )}
                      </td>
                      <td className="num">
                        {fmt(
                          it.protein_g == null
                            ? null
                            : it.protein_g * it.servings,
                        )}{" "}
                        g
                      </td>
                    </tr>
                  ))}
                </tbody>
                <tfoot>
                  <tr>
                    <td>Total</td>
                    <td />
                    <td className="num">{fmt(plate.totals.calories)}</td>
                    <td className="num">{fmt(plate.totals.protein_g)} g</td>
                  </tr>
                </tfoot>
              </table>
            </div>
          );
        })}
      </div>

      {group.attempts && group.attempts.length > 0 && (
        <details className="how">
          <summary>
            How this plan was built · {group.trace?.length ?? 0} tool calls,{" "}
            {group.attempts.length} submission
            {group.attempts.length === 1 ? "" : "s"}
          </summary>
          <ol className="attempts">
            {group.attempts.map((a) => (
              <li key={a.attempt_no} className={a.passed ? "ok" : "rejected"}>
                Submission {a.attempt_no}:{" "}
                {a.passed ? "passed verification" : "rejected by the verifier"}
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
        </details>
      )}
    </section>
  );
}

export function GroupView({
  days,
  profile,
}: {
  days: MenuDays;
  profile: Profile | null;
}) {
  const [restrictions, setRestrictions] = useState<Restriction[]>([]);
  const [date, setDate] = useState(days.dates[0] ?? "");
  const meals = days.meals[date] ?? [];
  const [meal, setMeal] = useState(
    meals.includes("Lunch") ? "Lunch" : (meals[0] ?? ""),
  );
  const [note, setNote] = useState("");
  const [members, setMembers] = useState<GroupMemberDraft[]>(() => [
    {
      name: profile?.name ?? "",
      restrictions: profile?.restrictions ?? [],
      preferences: "",
    },
    emptyMember(),
  ]);
  const [history, setHistory] = useState<GroupListItem[]>([]);
  const [group, setGroup] = useState<GroupMeal | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const busy = submitting || group?.status === "running";

  const refreshHistory = () =>
    api
      .groups()
      .then(setHistory)
      .catch(() => undefined);

  useEffect(() => {
    api
      .restrictions()
      .then(setRestrictions)
      .catch((e) => setError(e.message));
    refreshHistory();
  }, []);

  useEffect(() => {
    if (!meals.includes(meal))
      setMeal(meals.includes("Lunch") ? "Lunch" : (meals[0] ?? ""));
  }, [date]);

  // Poll while the agent is working.
  useEffect(() => {
    if (!group || group.status !== "running") return;
    let cancelled = false;
    const t = setTimeout(async () => {
      try {
        const next = await api.group(group.group_id);
        if (cancelled) return;
        setGroup(next);
        if (next.status !== "running") refreshHistory();
      } catch {
        if (!cancelled) setGroup((g) => (g ? { ...g } : g));
      }
    }, POLL_MS);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
  }, [group]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const created = await api.createGroup(
        date,
        meal,
        note,
        members.map((m) => ({ ...m, name: m.name.trim() })),
      );
      setGroup(created);
      refreshHistory();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSubmitting(false);
    }
  }

  async function open(id: number) {
    setError(null);
    try {
      setGroup(await api.group(id));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  async function remove() {
    if (
      !group ||
      !window.confirm("Delete this group meal, its photos and ratings?")
    )
      return;
    try {
      await api.deleteGroup(group.group_id);
      setGroup(null);
      refreshHistory();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  if (days.dates.length === 0) {
    return <p className="notice">No menus are loaded yet.</p>;
  }

  return (
    <div className="view">
      <h2>Eat together</h2>
      <p className="muted">
        Add who's coming and what each person can't eat. The planner picks one
        dining hall where everyone has something good, builds a plate for each
        person, and checks every plate against that person's allergens and diet.
      </p>

      <form onSubmit={submit} className="planner-form">
        <div className="row">
          <label>
            Date
            <select
              value={date}
              onChange={(e) => setDate(e.target.value)}
              disabled={busy}
            >
              {days.dates.map((d) => (
                <option key={d} value={d}>
                  {dayLabel(d)}
                </option>
              ))}
            </select>
          </label>
          <label>
            Meal
            <select
              value={meal}
              onChange={(e) => setMeal(e.target.value)}
              disabled={busy}
            >
              {meals.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          </label>
        </div>

        <div className="members">
          {members.map((m, i) => (
            <MemberEditor
              key={i}
              index={i}
              member={m}
              restrictions={restrictions}
              disabled={busy}
              onChange={(next) =>
                setMembers(members.map((old, j) => (j === i ? next : old)))
              }
              onRemove={
                members.length > 2
                  ? () => setMembers(members.filter((_, j) => j !== i))
                  : undefined
              }
            />
          ))}
        </div>
        {members.length < MAX_MEMBERS && (
          <button
            type="button"
            className="secondary"
            onClick={() => setMembers([...members, emptyMember()])}
            disabled={busy}
          >
            + Add person
          </button>
        )}
        <p className="muted small">
          Allergies and diets only count when they're ticked: the verifier
          enforces those, while preferences are suggestions to the AI.
        </p>

        <label>
          Note for the group (optional)
          <textarea
            value={note}
            onChange={(e) => setNote(e.target.value)}
            maxLength={500}
            rows={2}
            placeholder="e.g. somewhere quick, we have class at 1"
            disabled={busy}
          />
        </label>
        <button type="submit" className="primary" disabled={busy || !meal}>
          {busy ? "Planning…" : "Find a hall for everyone"}
        </button>
      </form>

      {error && (
        <div className="error" role="alert">
          {error}
        </div>
      )}

      {group?.status === "running" && (
        <PlanProgress
          plan={group}
          title="Finding a hall for everyone"
          steps={STEPS}
          note="This usually takes 1–4 minutes. You can leave this page; it will show up under Past group meals."
        />
      )}
      {group?.status === "error" && (
        <div className="error" role="alert">
          {group.summary ?? "Something went wrong while planning."}
        </div>
      )}
      {group && group.status !== "running" && group.status !== "error" && (
        <>
          <GroupResult group={group} restrictions={restrictions} />
          <GroupFeed
            group={group}
            onChange={(g) => {
              setGroup(g);
              refreshHistory();
            }}
          />
          <button type="button" className="link danger" onClick={remove}>
            Delete this group meal
          </button>
        </>
      )}

      {history.length > 0 && (
        <section aria-label="Past group meals">
          <h3>Past group meals</h3>
          <ul className="history">
            {history.map((h) => (
              <li key={h.group_id}>
                <button
                  type="button"
                  className={group?.group_id === h.group_id ? "active" : ""}
                  onClick={() => open(h.group_id)}
                >
                  <strong>
                    {dayLabel(h.meal_date)} · {h.meal}
                  </strong>
                  <span className="muted">
                    {h.member_names.join(", ")}
                    {h.hall_name && <> · {h.hall_name}</>}
                  </span>
                  {h.average_rating != null && (
                    <span className="rating-badge">★ {h.average_rating}</span>
                  )}
                  <span className={`pill pill-${h.status}`}>
                    {h.status.replace("_", " ")}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
