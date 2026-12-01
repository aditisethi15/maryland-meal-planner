import { useEffect, useState } from "react";
import { ApiError, AUTH_EXPIRED_EVENT, api } from "./api";
import type { Hall, MenuDays, Profile } from "./types";
import { HistoryView } from "./views/HistoryView";
import { LoginView } from "./views/LoginView";
import { MenuView } from "./views/MenuView";
import { PlannerView } from "./views/PlannerView";
import { ProfileView } from "./views/ProfileView";
import { TrackerView } from "./views/TrackerView";

type View = "plan" | "track" | "menus" | "history" | "profile";

const TABS: { id: View; label: string }[] = [
  { id: "plan", label: "Plan" },
  { id: "track", label: "Track" },
  { id: "menus", label: "Menus" },
  { id: "history", label: "History" },
  { id: "profile", label: "Profile" },
];

function viewFromHash(): View {
  const id = window.location.hash.slice(1);
  return TABS.some((t) => t.id === id) ? (id as View) : "plan";
}

/** undefined = still checking the session; null = logged out. */
type Session = Profile | null | undefined;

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

  const [profile, setProfile] = useState<Session>(undefined);
  const [days, setDays] = useState<MenuDays | null>(null);
  const [halls, setHalls] = useState<Hall[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [plansVersion, setPlansVersion] = useState(0);

  // Who is logged in? A 401 here just means "show the login screen".
  useEffect(() => {
    api
      .me()
      .then(setProfile)
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) setProfile(null);
        else setError(e.message);
      });
  }, []);

  // Any request that comes back 401 (e.g. the session expired) sends the user back to login.
  useEffect(() => {
    const onExpired = () => setProfile(null);
    window.addEventListener(AUTH_EXPIRED_EVENT, onExpired);
    return () => window.removeEventListener(AUTH_EXPIRED_EVENT, onExpired);
  }, []);

  useEffect(() => {
    if (!profile) return;
    Promise.all([api.menuDays(), api.halls()])
      .then(([d, h]) => {
        setDays(d);
        setHalls(h);
      })
      .catch((e) => setError(e.message));
    // Only reload when a different user logs in, not on every profile edit.
  }, [profile?.user_id]);

  async function logout() {
    try {
      await api.logout();
    } finally {
      setProfile(null);
      setDays(null);
      setView("plan");
    }
  }

  if (profile === undefined && !error) {
    return (
      <div className="app">
        <p className="muted">Loading…</p>
      </div>
    );
  }

  if (profile === null) {
    return (
      <div className="app">
        <LoginView
          onLoggedIn={(p) => {
            setError(null);
            setProfile(p);
          }}
        />
      </div>
    );
  }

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
        {profile && (
          <div className="account">
            <span className="muted">{profile.name}</span>
            <button type="button" className="link" onClick={logout}>
              Log out
            </button>
          </div>
        )}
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
            profile={profile ?? null}
            onPlanCreated={() => setPlansVersion((v) => v + 1)}
            goToProfile={() => setView("profile")}
          />
        )}
        {view === "track" && <TrackerView refreshKey={plansVersion} />}
        {days && view === "menus" && <MenuView days={days} halls={halls} />}
        {view === "history" && <HistoryView halls={halls} refreshKey={plansVersion} />}
        {view === "profile" && profile && <ProfileView profile={profile} onSaved={setProfile} />}
      </main>
    </div>
  );
}
