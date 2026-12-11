"""Stats for one game (members only) and the site-wide leaderboard. Read-only; see stats.py."""
import json
from collections import defaultdict
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, defer, selectinload

from . import engine, stats
from .auth import current_user
from .db import Game, GamePlayer, User, get_db
from .service import player_for, user_brief

router = APIRouter(prefix="/api")

_HEAVY = (defer(Game.engine_state), defer(Game.map_text), defer(Game.geometry_json))


def _solo_winner(g: Game):
    result = json.loads(g.result) if g.result else None
    return result["powers"][0] if result and result.get("type") == "solo" and result.get("powers") else None


def _game_stats(db: Session, g: Game) -> dict:
    return stats.for_game(
        g.id, g.updated_at.isoformat() if g.updated_at else "",
        lambda: db.execute(select(Game.engine_state).where(Game.id == g.id)).scalar_one(),
        finished=g.status == "finished",
        winner=_solo_winner(g),
    )


@router.get("/games/{gid}/stats")
def game_stats(gid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    g = db.get(Game, gid, options=_HEAVY)
    if not g:
        raise HTTPException(404, "Game not found")
    if not player_for(g, user.id):
        raise HTTPException(403, "You're not in this game")
    if g.status == "forming":
        raise HTTPException(404, "No stats until the game starts")
    out = dict(_game_stats(db, g))
    out["players"] = {p.power: user_brief(p.user) for p in g.players if p.power}
    # badges go to people: powers nobody plays (civil disorder) don't earn them
    out["badges"] = [b2 for b in out.get("badges", []) if (b2 := {**b, "powers": [p for p in b["powers"] if p in out["players"]]})["powers"]]
    out["catalog"] = stats.catalog()
    out["badge_catalog"] = stats.badge_catalog()
    out["phase_label"] = engine.phase_label(g.phase)
    return out


@router.get("/stats/leaderboard")
def leaderboard(
    scope: Literal["all", "finished"] = "all",
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Every player's totals over the games they've played (all started games, or only finished ones), plus
    single-game records and the fiercest rivalries. Counts only: no orders, press or targets leave a game."""
    q = select(Game).where(Game.status.in_(["finished"] if scope == "finished" else ["active", "finished"]))
    games = db.execute(q.options(*_HEAVY, selectinload(Game.players).selectinload(GamePlayer.user))).scalars().all()

    rows: dict = {}
    records: dict = {}
    rivals = defaultdict(int)  # (taker user id, loser user id) -> centers
    users: dict = {}
    summable = [k for k in stats.STAT_KEYS if k not in ("sc_final", "sc_peak")]

    for g in games:
        try:
            st = _game_stats(db, g)
        except (ValueError, KeyError, TypeError):
            continue  # a game whose history we can't read shouldn't take the leaderboard down
        result = json.loads(g.result) if g.result else None
        by_power = {p.power: p for p in g.players if p.power}
        for power, gp in by_power.items():
            ps = st["powers"].get(power)
            if ps is None:
                continue
            u = gp.user
            users[u.id] = u
            r = rows.setdefault(u.id, {
                "user": user_brief(u), "games": 0, "finished": 0, "solos": 0, "draws": 0, "eliminated": 0,
                "score": 0.0, "badges": 0, "sc_peak": 0, "sc_final_sum": 0, **{k: 0 for k in summable},
            })
            r["games"] += 1
            r["badges"] += sum(power in b["powers"] for b in st.get("badges", []))
            for k in summable:
                r[k] += ps[k]
            r["sc_peak"] = max(r["sc_peak"], ps["sc_peak"])
            if power in st.get("eliminated", {}):
                r["eliminated"] += 1
            if g.status == "finished":
                r["finished"] += 1
                r["sc_final_sum"] += ps["sc_final"]
                winners = (result or {}).get("powers") or []
                if power in winners:
                    if result.get("type") == "solo":
                        r["solos"] += 1
                        r["score"] += 1.0
                    else:
                        r["draws"] += 1
                        r["score"] += 1.0 / len(winners)
            for k in stats.STAT_KEYS:
                v = ps[k]
                best = records.get(k)
                if v > 0 and (best is None or v > best["value"]):
                    records[k] = {"value": v, "user": user_brief(u), "power": power,
                                  "game": {"id": g.id, "name": g.name, "member": player_for(g, user.id) is not None}}
        for rv in st.get("rivalries", []):
            a, b = by_power.get(rv["power"]), by_power.get(rv["other"])
            if a and b and a.user_id != b.user_id:
                rivals[(a.user_id, b.user_id)] += rv["taken"]

    for r in rows.values():
        r["score"] = round(r["score"], 2)
        r["avg_final"] = round(r.pop("sc_final_sum") / r["finished"], 1) if r["finished"] else None
    top_rivals = sorted(rivals.items(), key=lambda kv: -kv[1])[:8]
    return {
        "scope": scope,
        "rows": sorted(rows.values(), key=lambda r: (-r["score"], -r["games"], r["user"]["display_name"])),
        "records": records,
        "rivalries": [{"taker": user_brief(users[a]), "loser": user_brief(users[b]), "taken": n} for (a, b), n in top_rivals],
        "catalog": stats.catalog(),
        "me": user.id,
    }
