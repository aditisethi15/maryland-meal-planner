import { useEffect, useState } from "react";
import { api } from "./api";
import type { Hall, MenuDays, Profile } from "./types";
import { HistoryView } from "./views/HistoryView";
import { MenuView } from "./views/MenuView";
import { PlannerView } from "./views/PlannerView";
import { ProfileView } from "./views/ProfileView";

type View = "plan" | "menus" | "history" | "profile";

const TABS: { id: View; label: string }[] = [
  { id: "plan", label: "Plan" },
  { id: "menus", label: "Menus" },
  { id: "history", label: "History" },
  { id: "profile", label: "Profile" },
];

function viewFromHash(): View {
  const id = window.location.hash.slice(1);
  return TABS.some((t) => t.id === id) ? (id as View) : "plan";
}

export default function App() {
  const [view, setViewState] = useState<View>(viewFromHash);
  const setView = (v: View) => {
    window.location.hash = v;
    setViewState(v);
  };

  useEffect(() => {
    const onHash = () => setViewState(viewFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  const [days, setDays] = useState<MenuDays | null>(null);
  const [halls, setHalls] = useState<Hall[]>([]);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [plansVersion, setPlansVersion] = useState(0);

  useEffect(() => {
    Promise.all([api.menuDays(), api.halls(), api.me()])
      .then(([d, h, p]) => {
        setDays(d);
        setHalls(h);
        setProfile(p);
      })
      .catch((e) => setError(e.message));
  }, []);

  return (
    <div className="app">
      <header>
        <h1>Maryland Meal Planner</h1>
        <nav>
          {TABS.map((t) => (
            <button
              key={t.id}
              className={view === t.id ? "active" : ""}
              aria-current={view === t.id ? "page" : undefined}
              onClick={() => setView(t.id)}
            >
              {t.label}
            </button>
          ))}
        </nav>
      </header>
      <main>
        {error && (
          <div className="error" role="alert">
            {error}
          </div>
        )}
        {!error && !days && <p className="muted">Loading…</p>}
        {days && view === "plan" && (
          <PlannerView
            days={days}
            halls={halls}
            profile={profile}
            onPlanCreated={() => setPlansVersion((v) => v + 1)}
            goToProfile={() => setView("profile")}
          />
        )}
        {days && view === "menus" && <MenuView days={days} halls={halls} />}
        {view === "history" && <HistoryView halls={halls} refreshKey={plansVersion} />}
        {view === "profile" && profile && <ProfileView profile={profile} onSaved={setProfile} />}
      </main>
    </div>
  );
}
