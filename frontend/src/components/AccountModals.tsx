import { useEffect, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { api } from "../api";

function Modal({ title, busy, onClose, children }: { title: string; busy: boolean; onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && !busy && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onClose]);
  return createPortal(
    <div className="modal-bg" onClick={() => !busy && onClose()}>
      <div className="modal card" role="dialog" aria-label={title} onClick={(e) => e.stopPropagation()}>
        <h2>{title}</h2>
        {children}
      </div>
    </div>,
    document.body,
  );
}

/** Signed in: change your own password. Other devices get signed out. */
export function ChangePasswordModal({ onClose, onDone }: { onClose: () => void; onDone: (m: string) => void }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    if (next !== confirm) return setError("The new passwords don't match");
    setBusy(true);
    setError(null);
    try {
      await api.post("/auth/password", { current_password: current, new_password: next });
      onDone("Password changed. Your other devices are signed out.");
      onClose();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <Modal title="Change password" busy={busy} onClose={onClose}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <label>
          Current password
          <input type="password" autoFocus value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" required />
        </label>
        <label>
          New password <small className="muted">(at least 8 characters)</small>
          <input type="password" value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" minLength={8} required />
        </label>
        <label>
          New password again
          <input type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="new-password" minLength={8} required />
        </label>
        {error && <div className="error">{error}</div>}
        <div className="row" style={{ justifyContent: "flex-end", marginTop: 14 }}>
          <button type="button" className="btn ghost" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button type="submit" className="btn primary" disabled={busy}>
            {busy ? "Saving…" : "Change password"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

/** Site admin: make a one-time reset link for someone who forgot their password, to send them yourself. */
export function ResetLinkModal({ onClose }: { onClose: () => void }) {
  const [username, setUsername] = useState("");
  const [link, setLink] = useState<{ username: string; url: string } | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const make = async () => {
    const name = username.trim().replace(/^@/, "");
    if (!name) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api.post<{ username: string; path: string }>(`/admin/users/${encodeURIComponent(name)}/reset-link`);
      setLink({ username: r.username, url: `${location.origin}/${r.path}` });
      setCopied(false);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const copy = async () => {
    if (!link) return;
    try {
      await navigator.clipboard.writeText(link.url);
      setCopied(true);
    } catch {
      setError("Couldn't copy — select the link and copy it by hand");
    }
  };

  return (
    <Modal title="Reset someone's password" busy={busy} onClose={onClose}>
      <p className="muted small">
        Makes a one-time link, good for 24 hours, that lets them choose a new password. Send it to them yourself. Making a new link cancels any
        earlier one.
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          make();
        }}
      >
        <label>
          Username
          <input autoFocus value={username} onChange={(e) => setUsername(e.target.value)} autoCapitalize="none" placeholder="@username" required />
        </label>
        {error && <div className="error">{error}</div>}
        {link && (
          <label>
            <span className="small">Reset link for @{link.username}</span>
            <input readOnly value={link.url} onFocus={(e) => e.target.select()} />
          </label>
        )}
        <div className="row" style={{ justifyContent: "flex-end", marginTop: 14 }}>
          <button type="button" className="btn ghost" onClick={onClose} disabled={busy}>
            Done
          </button>
          {link && (
            <button type="button" className="btn" onClick={copy}>
              {copied ? "Copied" : "Copy link"}
            </button>
          )}
          <button type="submit" className="btn primary" disabled={busy}>
            {busy ? "Making…" : link ? "Make a new link" : "Make link"}
          </button>
        </div>
      </form>
    </Modal>
  );
}
