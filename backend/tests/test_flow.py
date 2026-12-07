import json
from datetime import timedelta

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import service  # noqa: E402
from app.db import Game, SessionLocal, utcnow  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def clients():
    with TestClient(app) as base:
        made = {}
        for name in ("alice", "bob", "carol"):
            c = TestClient(app)
            r = c.post("/api/auth/login", json={"username": name, "password": "password123"})
            if r.status_code != 200:
                r = c.post("/api/auth/register", json={"username": name, "password": "password123"})
            assert r.status_code == 200, r.text
            made[name] = c
        yield made


def test_auth(clients):
    assert clients["alice"].get("/api/me").json()["username"] == "alice"
    anon = TestClient(app)
    assert anon.get("/api/me").status_code == 401
    assert anon.post("/api/auth/login", json={"username": "alice", "password": "nope"}).status_code == 401
    assert anon.post("/api/auth/login", json={"username": "ALICE", "password": "password123"}).status_code == 200
    assert anon.post("/api/auth/register", json={"username": "Alice", "password": "password123"}).status_code == 409


def test_friends(clients):
    a, b = clients["alice"], clients["bob"]
    assert a.post("/api/friends/request", json={"username": "bob"}).json()["status"] == "pending"
    inc = b.get("/api/friends").json()["incoming"]
    assert len(inc) == 1 and inc[0]["user"]["username"] == "alice"
    assert b.post(f"/api/friends/{inc[0]['id']}/accept").status_code == 200
    assert a.get("/api/friends").json()["friends"][0]["user"]["username"] == "bob"
    assert a.post("/api/friends/request", json={"username": "nobody"}).status_code == 404


def test_full_game(clients):
    a, b, c = clients["alice"], clients["bob"], clients["carol"]
    g = a.post("/api/games", json={"name": "Old Guard", "deadline_minutes": 60, "assignment": "choice"}).json()
    gid, code = g["id"], g["invite_code"]

    bob_id = b.get("/api/me").json()["id"]
    carol_id = c.get("/api/me").json()["id"]
    assert a.post(f"/api/games/{gid}/invite", json={"user_id": carol_id}).status_code == 403  # not a friend
    assert a.post(f"/api/games/{gid}/invite", json={"user_id": bob_id}).status_code == 200
    invites = b.get("/api/games").json()["invites"]
    assert invites and invites[0]["game"]["id"] == gid
    assert c.get(f"/api/games/{gid}").status_code == 403
    assert b.post(f"/api/games/{gid}/join").status_code == 200
    assert c.post(f"/api/games/{gid}/join").status_code == 403
    assert c.post(f"/api/games/code/{code}/join").status_code == 200

    assert a.post(f"/api/games/{gid}/power", json={"power": "FRANCE"}).status_code == 200
    assert b.post(f"/api/games/{gid}/power", json={"power": "FRANCE"}).status_code == 409
    assert b.post(f"/api/games/{gid}/power", json={"power": "GERMANY"}).status_code == 200
    assert b.post(f"/api/games/{gid}/start").status_code == 403

    # lobby chat
    assert c.post(f"/api/games/{gid}/messages", json={"to": "GLOBAL", "body": "hi all"}).status_code == 200

    g = a.post(f"/api/games/{gid}/start").json()
    assert g["status"] == "active" and g["phase"] == "S1901M" and g["my_power"] == "FRANCE"
    assert "A PAR - BUR" in g["possible_orders"]["PAR"]
    powers = {p["username"]: p["power"] for p in g["players"]}
    assert powers["bob"] == "GERMANY" and powers["carol"] not in ("FRANCE", "GERMANY", None)

    # orders
    assert a.post(f"/api/games/{gid}/orders", json={"orders": ["A PAR - MOS"]}).status_code == 400
    assert a.post(f"/api/games/{gid}/orders", json={"orders": ["A PAR - BUR", "A PAR H"]}).status_code == 400
    assert a.post(f"/api/games/{gid}/orders", json={"orders": ["a par - bur", "A MAR S A PAR - BUR"]}).json()["orders"] == [
        "A PAR - BUR",
        "A MAR S A PAR - BUR",
    ]
    assert b.post(f"/api/games/{gid}/orders", json={"orders": ["A MUN - BUR"]}).status_code == 200
    # bob can't see alice's orders
    assert b.get(f"/api/games/{gid}").json()["my_orders"] == ["A MUN - BUR"]

    # press: private france -> germany
    assert a.post(f"/api/games/{gid}/messages", json={"to": "GERMANY", "body": "Stay out of Burgundy"}).status_code == 200
    assert a.post(f"/api/games/{gid}/messages", json={"to": "FRANCE", "body": "self"}).status_code == 400
    bodies = lambda cl: [m["body"] for m in cl.get(f"/api/games/{gid}/messages").json()]  # noqa: E731
    assert "Stay out of Burgundy" in bodies(b)
    assert "Stay out of Burgundy" not in bodies(c)
    assert "carol: hi all" in bodies(a)

    # readiness -> adjudication
    a.post(f"/api/games/{gid}/ready", json={"ready": True})
    b.post(f"/api/games/{gid}/ready", json={"ready": True})
    assert a.get(f"/api/games/{gid}").json()["phase"] == "S1901M"
    g = c.post(f"/api/games/{gid}/ready", json={"ready": True}).json()
    assert g["phase"] == "F1901M"
    units = g["board"]["units"]
    assert "A BUR" in units["FRANCE"] and "A MUN" in units["GERMANY"]
    assert g["history"] == ["S1901M"]
    h = a.get(f"/api/games/{gid}/history/S1901M").json()
    assert h["orders"]["FRANCE"] == ["A PAR - BUR", "A MAR S A PAR - BUR"]
    assert "bounce" in h["results"]["A MUN"]

    # deadline: nobody ready, clock runs out -> holds
    db = SessionLocal()
    game = db.get(Game, gid)
    game.deadline_at = utcnow() - timedelta(seconds=1)
    db.commit()
    db.close()
    assert gid in service.due_game_ids()
    assert service.process_if_ready(gid, force=True)
    g = a.get(f"/api/games/{gid}").json()
    assert g["phase"] == "S1902M"  # all units held: no centers change, winter is skipped
    assert g["deadline_at"] is not None

    # adjacency overlay comes straight from the engine map
    adj = {(e["a"], e["b"]): e["type"] for e in c.get(f"/api/games/{gid}/adjacency").json()}
    assert adj[("MAR", "PIE")] == "both"
    assert adj[("KIE", "MUN")] == "army"
    assert adj[("LON", "NTH")] == "fleet"
    assert adj[("POR", "SPA")] == "army" and adj[("POR", "SPA/NC")] == "fleet"
    assert ("MAR", "SPA") in adj and ("MAR", "SPA/SC") in adj and ("MAR", "SPA/NC") not in adj

    # sandbox: start from a past phase, adjudicate for any power, nothing saved
    sb = b.post(f"/api/games/{gid}/sandbox", json={"phase": "S1901M"}).json()
    assert sb["board"]["phase"] == "S1901M" and "A PAR" in sb["board"]["units"]["FRANCE"]
    assert "A PAR - PIC" in sb["possible"]["FRANCE"]["PAR"] and "ENGLAND" in sb["possible"]
    nxt = b.post(
        f"/api/games/{gid}/sandbox",
        json={"state": sb["state"], "orders": {"FRANCE": ["A PAR - PIC", "A MAR - GAS"], "ENGLAND": ["F LON - ENG", "A LVP - PAR"]}},
    ).json()
    assert nxt["board"]["phase"] == "F1901M" and nxt["last"]["phase"] == "S1901M"
    assert {"A PIC", "A GAS"} <= set(nxt["board"]["units"]["FRANCE"]) and "F ENG" in nxt["board"]["units"]["ENGLAND"]
    assert nxt["last"]["orders"]["ENGLAND"] == ["F LON - ENG", "A LVP - PAR"]  # the illegal order is void
    assert nxt["last"]["results"]["A LVP"] == ["void"] and "A LVP" in nxt["board"]["units"]["ENGLAND"]
    live = b.post(f"/api/games/{gid}/sandbox", json={}).json()
    assert live["board"]["phase"] == "S1902M"
    assert b.post(f"/api/games/{gid}/sandbox", json={"phase": "S1950M"}).status_code == 400
    assert b.post(f"/api/games/{gid}/sandbox", json={"state": "{not json"}).status_code == 400
    # request size is bounded
    assert b.post(f"/api/games/{gid}/sandbox", json={"state": sb["state"], "orders": {"FRANCE": ["A PAR H"] * 61}}).status_code == 422
    assert b.post(f"/api/games/{gid}/sandbox", json={"state": sb["state"], "orders": {"FRANCE": ["A" * 65]}}).status_code == 422
    assert b.post(f"/api/games/{gid}/sandbox", json={"state": sb["state"], "orders": {f"P{i}": [] for i in range(41)}}).status_code == 422
    assert a.get(f"/api/games/{gid}").json()["phase"] == "S1902M" and a.get(f"/api/games/{gid}").json()["history"] == ["S1901M", "F1901M"]

    # draw by unanimous vote of players
    for cl in (a, b, c):
        g = cl.post(f"/api/games/{gid}/draw", json={"vote": True}).json()
    assert g["status"] == "finished" and g["result"]["type"] == "draw"
    # all press revealed after the game ends
    assert "Stay out of Burgundy" in bodies(c)


def test_websocket_push(clients):
    a, b = clients["alice"], clients["bob"]
    g = a.post("/api/games", json={"name": "WS", "deadline_minutes": None}).json()
    b.post(f"/api/games/code/{g['invite_code']}/join")
    with b.websocket_connect("/ws") as ws:
        a.post(f"/api/games/{g['id']}/messages", json={"to": "GLOBAL", "body": "ping"})
        evt = json.loads(ws.receive_text())
        assert evt["type"] == "message" and evt["message"]["body"] == "alice: ping"


def test_civil_disorder_and_retreats():
    """One human, six CD powers: dislodgements of CD units and winter adjustments must not stall."""
    from app import engine

    eng = engine.new_game()
    engine.process(eng, {"FRANCE": ["A PAR - PIC", "A MAR - GAS"], "GERMANY": ["A MUN - BUR"]})
    engine.process(eng, {"FRANCE": ["A GAS - BUR", "A PIC S A GAS - BUR"]})
    assert eng.get_current_phase() == "F1901R"
    assert engine.needs_orders(eng, "GERMANY") and not engine.needs_orders(eng, "FRANCE")
    engine.process(eng, {})  # CD retreat -> disband
    assert eng.get_current_phase() == "W1901A"
    engine.process(eng, {})
    assert eng.get_current_phase() == "S1902M"


def test_timer_controls(clients):
    from datetime import datetime, timezone

    a, b = clients["alice"], clients["bob"]
    g = a.post("/api/games", json={"name": "Clock", "deadline_minutes": 1440, "weekend_deadline_minutes": 2880,
                                    "timezone": "America/New_York"}).json()
    gid = g["id"]
    assert g["weekend_deadline_minutes"] == 2880 and g["timezone"] == "America/New_York" and g["can_admin"]
    assert a.post("/api/games", json={"name": "x", "timezone": "Mars/Base"}).status_code == 400
    assert b.post(f"/api/games/code/{g['invite_code']}/join").status_code == 200
    assert b.post(f"/api/games/{gid}/timer", json={"extend_minutes": 60}).status_code == 403
    assert not b.get(f"/api/games/{gid}").json()["can_admin"]

    # weekday/weekend schedule (Sat 2026-12-05 / Wed 2026-12-02, noon New York)
    db = SessionLocal()
    game = db.get(Game, gid)
    assert service.phase_minutes(game, datetime(2026, 12, 5, 17, tzinfo=timezone.utc)) == 2880
    assert service.phase_minutes(game, datetime(2026, 12, 2, 17, tzinfo=timezone.utc)) == 1440
    # Sat 03:00 UTC is still Friday evening in New York
    assert service.phase_minutes(game, datetime(2026, 12, 5, 3, tzinfo=timezone.utc)) == 1440
    db.close()

    # start the game, then adjust the current phase
    assert a.post(f"/api/games/{gid}/start").status_code == 200
    g = a.get(f"/api/games/{gid}").json()
    before = datetime.fromisoformat(g["deadline_at"])
    g = a.post(f"/api/games/{gid}/timer", json={"extend_minutes": 90}).json()
    assert (datetime.fromisoformat(g["deadline_at"]) - before).total_seconds() == 90 * 60
    assert a.post(f"/api/games/{gid}/timer", json={"extend_minutes": -10000}).status_code == 400
    g = a.post(f"/api/games/{gid}/timer", json={"deadline_at": None}).json()
    assert g["deadline_at"] is None and g["deadline_minutes"] == 1440  # paused this phase only

    # one-shot override for the next phase, then back to the schedule
    g = a.post(f"/api/games/{gid}/timer", json={"next_deadline_minutes": 30}).json()
    assert g["next_deadline_minutes"] == 30
    assert service.process_if_ready(gid, force=True)
    g = a.get(f"/api/games/{gid}").json()
    left = datetime.fromisoformat(g["deadline_at"]) - utcnow()
    assert 25 * 60 < left.total_seconds() <= 30 * 60 and g["next_deadline_minutes"] is None
    assert service.process_if_ready(gid, force=True)
    left = datetime.fromisoformat(a.get(f"/api/games/{gid}").json()["deadline_at"]) - utcnow()
    assert left.total_seconds() > 23 * 3600

    # a change aimed at a phase that has already resolved is refused
    g = a.get(f"/api/games/{gid}").json()
    assert a.post(f"/api/games/{gid}/timer", json={"extend_minutes": 60, "phase": "S1901M"}).status_code == 409
    assert a.post(f"/api/games/{gid}/timer", json={"extend_minutes": 60, "phase": g["phase"]}).status_code == 200

    # the scheduler leaves a game alone once its clock was moved or stopped
    db = SessionLocal()
    game = db.get(Game, gid)
    game.deadline_at = utcnow() - timedelta(seconds=1)
    db.commit()
    db.close()
    assert gid in service.due_game_ids()
    a.post(f"/api/games/{gid}/timer", json={"deadline_at": None})
    assert not service.process_if_ready(gid, force=True, only_if_due=True)
    assert a.get(f"/api/games/{gid}").json()["phase"] == g["phase"]

    # change defaults mid-game
    g = a.post(f"/api/games/{gid}/timer", json={"deadline_minutes": 720, "weekend_deadline_minutes": None}).json()
    assert g["deadline_minutes"] == 720 and g["weekend_deadline_minutes"] is None


def test_missed_orders_wait(clients):
    """"wait" holds an overdue phase until everyone who owes orders has entered some."""
    a, b = clients["alice"], clients["bob"]
    g = a.post("/api/games", json={"name": "Patient", "deadline_minutes": 1440, "missed_orders": "wait"}).json()
    gid = g["id"]
    assert g["missed_orders"] == "wait"
    assert a.post("/api/games", json={"name": "x", "missed_orders": "maybe"}).status_code == 422
    assert b.post(f"/api/games/code/{g['invite_code']}/join").status_code == 200
    assert b.post(f"/api/games/{gid}/timer", json={"missed_orders": "process"}).status_code == 403
    assert a.post(f"/api/games/{gid}/start").status_code == 200
    phase = a.get(f"/api/games/{gid}").json()["phase"]

    def overdue():
        db = SessionLocal()
        db.get(Game, gid).deadline_at = utcnow() - timedelta(seconds=1)
        db.commit()
        db.close()

    # alice enters orders (not ready); bob enters nothing → the deadline waits
    unit = next(iter(a.get(f"/api/games/{gid}").json()["possible_orders"]))
    hold = next(o for o in a.get(f"/api/games/{gid}").json()["possible_orders"][unit] if o.endswith(" H"))
    assert a.post(f"/api/games/{gid}/orders", json={"orders": [hold]}).status_code == 200
    overdue()
    assert gid in service.due_game_ids()
    assert not service.process_if_ready(gid, force=True, only_if_due=True)
    assert a.get(f"/api/games/{gid}").json()["phase"] == phase

    # bob marking ready (even with no orders) is enough, and it resolves on the next tick
    assert b.post(f"/api/games/{gid}/ready", json={"ready": True}).status_code == 200
    assert a.get(f"/api/games/{gid}").json()["phase"] == phase  # alice isn't ready, deadline only
    assert service.process_if_ready(gid, force=True, only_if_due=True)
    phase = a.get(f"/api/games/{gid}").json()["phase"]

    # switching back to "process" lets an overdue phase resolve without the missing player
    overdue()
    assert not service.process_if_ready(gid, force=True, only_if_due=True)
    g = a.post(f"/api/games/{gid}/timer", json={"missed_orders": "process"}).json()
    assert g["missed_orders"] == "process"
    assert service.process_if_ready(gid, force=True, only_if_due=True)
    assert a.get(f"/api/games/{gid}").json()["phase"] != phase


def test_phase_lengths_by_kind(clients):
    """Retreats and builds can run on their own clock; movement keeps the weekday/weekend schedule."""
    from datetime import datetime, timezone

    a = clients["alice"]
    g = a.post("/api/games", json={"name": "Kinds", "deadline_minutes": 2880, "weekend_deadline_minutes": 4320,
                                    "retreat_deadline_minutes": 360, "build_deadline_minutes": 720,
                                    "timezone": "UTC"}).json()
    gid = g["id"]
    assert g["retreat_deadline_minutes"] == 360 and g["build_deadline_minutes"] == 720
    wed, sat = datetime(2026, 12, 2, 12, tzinfo=timezone.utc), datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
    db = SessionLocal()
    game = db.get(Game, gid)
    for phase, at, want in [("S1901M", wed, 2880), ("F1901M", sat, 4320), ("F1901R", sat, 360),
                            ("W1901A", wed, 720), ("W1901A", sat, 720)]:
        game.phase = phase
        assert service.phase_minutes(game, at) == want, phase
    game.build_deadline_minutes = None  # unset → falls back to the movement schedule
    game.phase = "W1901A"
    assert service.phase_minutes(game, sat) == 4320
    db.rollback()
    db.close()

    g = a.post(f"/api/games/{gid}/timer", json={"retreat_deadline_minutes": None, "build_deadline_minutes": 60}).json()
    assert g["retreat_deadline_minutes"] is None and g["build_deadline_minutes"] == 60 and g["deadline_minutes"] == 2880
    # turning the clock off clears the per-kind lengths too
    g = a.post(f"/api/games/{gid}/timer", json={"deadline_minutes": None}).json()
    assert g["build_deadline_minutes"] is None and g["weekend_deadline_minutes"] is None


def test_routeless_convoy_is_void_in_a_real_game(clients):
    """Order entry offers convoys from any coast to any coast; the server accepts them and adjudication decides."""
    a, b = clients["alice"], clients["bob"]
    g = a.post("/api/games", json={"name": "Convoys", "deadline_minutes": 60, "assignment": "choice"}).json()
    gid = g["id"]
    assert b.post(f"/api/games/code/{g['invite_code']}/join").status_code == 200
    assert a.post(f"/api/games/{gid}/power", json={"power": "ENGLAND"}).status_code == 200
    g = a.post(f"/api/games/{gid}/start").json()
    assert "LVP" in g["convoy"]["coasts"] and "A LVP" in g["convoy"]["armies"]
    assert a.post(f"/api/games/{gid}/orders", json={"orders": ["A LVP - MUN VIA"]}).status_code == 400  # not a coast
    r = a.post(f"/api/games/{gid}/orders", json={"orders": ["A LVP - NWY VIA", "F LON - NTH"]})
    assert r.status_code == 200, r.text
    assert service.process_if_ready(gid, force=True)
    h = a.get(f"/api/games/{gid}/history/S1901M").json()
    assert "A LVP - NWY VIA" in h["orders"]["ENGLAND"] and h["results"]["A LVP"] == ["void"]
    assert h["results"]["F LON"] == []
    assert "A LVP" in a.get(f"/api/games/{gid}").json()["board"]["units"]["ENGLAND"]  # it held


def test_admin_deletes_a_game_in_progress(clients):
    a, b = clients["alice"], clients["bob"]
    assert a.get("/api/me").json()["is_admin"] and not b.get("/api/me").json()["is_admin"]
    g = b.post("/api/games", json={"name": "Doomed", "deadline_minutes": 60, "assignment": "choice"}).json()
    gid = g["id"]
    assert a.post(f"/api/games/code/{g['invite_code']}/join").status_code == 200
    assert b.post(f"/api/games/{gid}/start").status_code == 200
    assert b.post(f"/api/games/{gid}/messages", json={"to": "GLOBAL", "body": "hello"}).status_code == 200
    assert a.delete(f"/api/games/{gid}").json() == {"deleted": True}
    assert b.get(f"/api/games/{gid}").status_code == 404
    assert a.delete(f"/api/games/{gid}").status_code == 404
    db = SessionLocal()
    from app.db import GamePlayer, Message
    assert not db.query(GamePlayer).filter_by(game_id=gid).count() and not db.query(Message).filter_by(game_id=gid).count()
    db.close()


def test_creator_deletes_their_game_in_progress(clients):
    a, b, c = clients["alice"], clients["bob"], clients["carol"]
    assert not b.get("/api/me").json()["is_admin"] and not c.get("/api/me").json()["is_admin"]
    g = b.post("/api/games", json={"name": "Mine", "deadline_minutes": 60, "assignment": "choice"}).json()
    gid = g["id"]
    assert c.post(f"/api/games/code/{g['invite_code']}/join").status_code == 200
    assert b.post(f"/api/games/{gid}/start").status_code == 200
    assert c.delete(f"/api/games/{gid}").status_code == 403  # a player who isn't the creator
    assert b.get(f"/api/games/{gid}").json()["can_admin"]
    assert b.delete(f"/api/games/{gid}").json() == {"deleted": True}
    assert c.get(f"/api/games/{gid}").status_code == 404
