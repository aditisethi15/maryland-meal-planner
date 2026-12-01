import { useState, type FormEvent } from "react";
import { api } from "../api";
import type { Profile } from "../types";

type Mode = "login" | "register";

export function LoginView({ onLoggedIn }: { onLoggedIn: (profile: Profile) => void }) {
  const [mode, setMode] = useState<Mode>("login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const profile = mode === "login" ? await api.login(email, password) : await api.register(name, email, password);
      onLoggedIn(profile);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  function switchMode(next: Mode) {
    setMode(next);
    setError(null);
  }

  return (
    <div className="auth">
      <section className="auth-hero">
        <span className="eyebrow">Yahentamitsi · South Campus · 251 North</span>
        <h1>Eat well in the dining halls.</h1>
        <p>
          Tell us your calorie and protein goals, allergens and diet. We build a day of meals from what the dining
          halls are actually serving, and check every item against the nutrition labels before you see it.
        </p>
      </section>
      <form className="planner-form" onSubmit={submit} aria-label={mode === "login" ? "Log in" : "Create account"}>
        <h2>{mode === "login" ? "Log in" : "Create an account"}</h2>
        {mode === "register" && (
          <label>
            Name
            <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} autoComplete="name" />
          </label>
        )}
        <label>
          Email
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
            autoComplete="email"
          />
        </label>
        <label>
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            minLength={mode === "register" ? 8 : undefined}
            maxLength={72}
            autoComplete={mode === "login" ? "current-password" : "new-password"}
          />
        </label>
        {error && (
          <div className="error" role="alert">
            {error}
          </div>
        )}
        <button className="primary" type="submit" disabled={busy}>
          {busy ? "Please wait…" : mode === "login" ? "Log in" : "Create account"}
        </button>
        <p className="muted">
          {mode === "login" ? (
            <>
              New here?{" "}
              <button type="button" className="link" onClick={() => switchMode("register")}>
                Create an account
              </button>
            </>
          ) : (
            <>
              Already have an account?{" "}
              <button type="button" className="link" onClick={() => switchMode("login")}>
                Log in
              </button>
            </>
          )}
        </p>
      </form>
    </div>
  );
}
