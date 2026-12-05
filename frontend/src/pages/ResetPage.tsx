import { useEffect, useState } from "react";
import { api } from "../api";
import type { UserBrief } from "../types";
import { Logo } from "./Lobby";

/** #/reset/<token>: choose a new password from a link the admin sent. Signs you in when done. */
export default function ResetPage({ token, onAuthed }: { token: string; onAuthed: (u: UserBrief) => void }) {
  const [username, setUsername] = useState<string | null>(null);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [dead, setDead] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api
      .get<{ username: string }>(`/auth/reset/${token}`)
      .then((r) => setUsername(r.username))
      .catch((e) => setDead((e as Error).message));
  }, [token]);

  const submit = async () => {
    if (password !== confirm) return setError("The passwords don't match");
    setBusy(true);
    setError(null);
    try {
      const u = await api.post<UserBrief>(`/auth/reset/${token}`, { new_password: password });
      location.hash = "#/";
      onAuthed(u);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <div className="center-page">
      <form
        className="card narrow"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <div className="auth-brand">
          <Logo /> Entente
        </div>
        <h2>Choose a new password</h2>
        {!username && !dead && <p className="muted">Checking your link…</p>}
        {dead && (
          <>
            <p className="muted">{dead}</p>
            <a className="btn" href="#/">
              Go to sign in
            </a>
          </>
        )}
        {username && (
          <>
            <p className="muted small">
              For <strong>@{username}</strong>. This signs you out everywhere else.
            </p>
            <input type="text" value={username} autoComplete="username" readOnly hidden />
            <label>
              New password <small className="muted">(at least 8 characters)</small>
              <input type="password" autoFocus value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" minLength={8} required />
            </label>
            <label>
              New password again
              <input type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="new-password" minLength={8} required />
            </label>
            {error && <div className="error">{error}</div>}
            <button className="btn primary big" disabled={busy}>
              {busy ? "Saving…" : "Set password and sign in"}
            </button>
          </>
        )}
      </form>
    </div>
  );
}
