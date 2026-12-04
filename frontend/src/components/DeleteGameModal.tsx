import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { api } from "../api";
import type { GameDetail } from "../types";

/** The game's creator or a site admin: delete a game for everyone. Once it has started, typing its name arms the button. */
export default function DeleteGameModal({ game, onClose, onError }: { game: GameDetail; onClose: () => void; onError: (m: string) => void }) {
  const started = game.status !== "forming";
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const armed = !started || typed.trim().toLowerCase() === game.name.trim().toLowerCase();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && !busy && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onClose]);

  const remove = async () => {
    if (!armed || busy) return;
    setBusy(true);
    try {
      await api.del(`/games/${game.id}`);
      location.hash = "#/";
    } catch (e) {
      onError((e as Error).message);
      setBusy(false);
      onClose();
    }
  };

  return createPortal(
    <div className="modal-bg" onClick={() => !busy && onClose()}>
      <div className="modal card" role="alertdialog" aria-labelledby="delete-title" onClick={(e) => e.stopPropagation()}>
        <h2 id="delete-title">Delete “{game.name}”?</h2>
        <p>
          {game.status === "active" ? "This game is in progress. " : game.status === "finished" ? "This game is finished. " : ""}
          It disappears for all {game.players.length} player{game.players.length === 1 ? "" : "s"}, with its orders, press and
          history. This can't be undone.
        </p>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            remove();
          }}
        >
          {started && (
            <label>
              <span className="small">Type the game's name to confirm</span>
              <input autoFocus value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={game.name} aria-label="Game name" />
            </label>
          )}
          <div className="row" style={{ justifyContent: "flex-end", marginTop: 14 }}>
            <button type="button" className="btn ghost" onClick={onClose} disabled={busy} autoFocus={!started}>
              Cancel
            </button>
            <button type="submit" className="btn danger" disabled={!armed || busy}>
              {busy ? "Deleting…" : "Delete game"}
            </button>
          </div>
        </form>
      </div>
    </div>,
    document.body,
  );
}
