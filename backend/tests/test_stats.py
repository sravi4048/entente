import random

from fastapi.testclient import TestClient

from app import engine, service, stats
from app.main import app


def _play(script):
    g = engine.new_game()
    for orders in script:
        engine.process(g, orders)
    return g


def test_territory_and_comeback():
    g = _play([
        {"FRANCE": ["A PAR - BUR"], "GERMANY": ["A MUN - RUH"]},
        {"FRANCE": ["A BUR S A RUH - BEL"], "GERMANY": ["A RUH - BEL"]},  # France helps Germany into Belgium
        {},  # W1901
        {"FRANCE": ["A BUR - MUN"]},
        {"FRANCE": ["A MUN H"]},  # ...then takes Munich, a home center
        {},  # W1902
        {"FRANCE": ["A MUN - BUR"]},
        {"GERMANY": ["A BER - MUN"]},  # Germany walks back in
    ])
    out = stats.compute(engine.dump(g))
    fr, ge = out["powers"]["FRANCE"], out["powers"]["GERMANY"]
    assert ge["neutrals"] == 1 and fr["supports_others"] == 1 and ge["supports_received"] == 1
    assert fr["taken"] == 1 and fr["homes_taken"] == 1
    assert ge["lost"] == 1 and ge["homes_lost"] == 1 and ge["homes_regained"] == 1
    assert fr["lost"] == 1 and ge["taken"] == 1
    assert "stabs" not in fr
    kinds = [e["kind"] for e in out["events"]]
    assert kinds.count("home") == 1 and kinds.count("regain") == 1 and "take" not in kinds  # both captures were homes
    assert next(a for a in out["awards"] if a["title"] == "Home Invader")["powers"] == ["FRANCE"]
    assert out["timeline"][0]["centers"]["RUSSIA"] == 4 and out["timeline"][-1]["centers"]["GERMANY"] == 4


def test_convoys_builds_and_bounces():
    g = _play([
        {"ENGLAND": ["F LON - NTH", "A LVP - YOR", "F EDI - NWG"], "GERMANY": ["F KIE - HOL"]},
        {"ENGLAND": ["F NTH C A YOR - NWY", "A YOR - NWY VIA", "F NWG - BAR"]},
        {"ENGLAND": ["F EDI B", "A LVP B"], "GERMANY": ["A KIE B"]},  # England gets one build, Germany's lands
        {"ENGLAND": ["F NTH - HEL"], "GERMANY": ["F HOL - NTH"]},
        {"ENGLAND": ["F HEL - HOL"], "GERMANY": ["A KIE - HOL"]},  # both bounce
    ])
    out = stats.compute(engine.dump(g))
    en, ge = out["powers"]["ENGLAND"], out["powers"]["GERMANY"]
    assert en["convoys"] == 1 and en["convoy_seas"] == 1 and en["ferried"] == 1 and en["ferried_others"] == 0
    assert en["fleets_built"] == 1 and en["armies_built"] == 0 and ge["armies_built"] == 1
    assert ge["bounces"] == 1 and en["bounces"] == 1


def test_random_games_do_not_crash():
    rng = random.Random(7)
    g = engine.new_game()
    for _ in range(40):
        if engine.is_done(g):
            break
        po = g.get_all_possible_orders()
        engine.process(g, {p: [rng.choice(po[l]) for l in g.get_orderable_locations(p) if po.get(l)] for p in engine.powers(g)})
    out = stats.compute(engine.dump(g))
    total = sum(s["sc_final"] for s in out["powers"].values())
    assert 22 <= total <= 34
    for s in out["powers"].values():
        assert s["moves_ok"] <= s["moves"] and s["sc_peak"] >= s["sc_final"]


def test_stats_api():
    with TestClient(app):
        a, b, c = TestClient(app), TestClient(app), TestClient(app)
        for cl, name in ((a, "stat_ann"), (b, "stat_ben"), (c, "stat_cy")):
            r = cl.post("/api/auth/register", json={"username": name, "password": "password123"})
            assert r.status_code == 200, r.text
        g = a.post("/api/games", json={"name": "Stats", "assignment": "choice"}).json()
        gid = g["id"]
        assert b.post(f"/api/games/code/{g['invite_code']}/join").status_code == 200
        assert a.get(f"/api/games/{gid}/stats").status_code == 404  # still forming
        a.post(f"/api/games/{gid}/power", json={"power": "FRANCE"})
        b.post(f"/api/games/{gid}/power", json={"power": "GERMANY"})
        assert a.post(f"/api/games/{gid}/start").status_code == 200
        a.post(f"/api/games/{gid}/orders", json={"orders": ["A PAR - BUR"]})
        b.post(f"/api/games/{gid}/orders", json={"orders": ["A MUN - BUR"]})
        assert service.process_if_ready(gid, force=True)

        s = a.get(f"/api/games/{gid}/stats").json()
        assert s["powers"]["FRANCE"]["bounces"] == 1 and s["players"]["GERMANY"]["username"] == "stat_ben"
        assert any(x["key"] == "taken" for x in s["catalog"]) and any(x["key"] == "et_tu" for x in s["badge_catalog"])
        assert all(set(b["powers"]) <= {"FRANCE", "GERMANY"} for b in s["badges"])  # only played powers earn badges
        assert c.get(f"/api/games/{gid}/stats").status_code == 403

        lb = c.get("/api/stats/leaderboard").json()
        ann = next(r for r in lb["rows"] if r["user"]["username"] == "stat_ann")
        assert ann["games"] >= 1 and ann["bounces"] >= 1 and ann["finished"] == 0
        assert lb["records"]["bounces"]["game"]["member"] is False or lb["records"]["bounces"]["user"]["username"] != "stat_ann"
        fin = c.get("/api/stats/leaderboard?scope=finished").json()
        assert all(r["user"]["username"] != "stat_ann" for r in fin["rows"])


def _badges(out):
    return {b["key"]: b["powers"] for b in out["badges"]}


def test_badges():
    g = _play([
        {"FRANCE": ["A PAR - BUR"], "GERMANY": ["A MUN - RUH"]},
        {"FRANCE": ["A BUR - MUN"], "GERMANY": ["A RUH S A BUR"]},  # Germany backs France, France walks into Munich
    ])
    b = _badges(stats.compute(engine.dump(g)))
    assert b["et_tu"] == ["FRANCE"]
    assert "fortress" not in b  # end-of-game badges wait for the end
    b = _badges(stats.compute(engine.dump(g), finished=True))
    assert "FRANCE" in b["fortress"] and "GERMANY" not in b["fortress"]

    g = _play([
        {"ENGLAND": ["F LON - NTH", "A LVP - YOR", "F EDI - NWG"]},
        {"ENGLAND": ["F NTH C A YOR - NWY", "A YOR - NWY VIA", "F NWG - BAR"]},
    ])
    b = _badges(stats.compute(engine.dump(g)))
    assert "long_haul" not in b and "ferryman" not in b  # one fleet, own army
    keys = {k for k, *_ in stats.BADGES}
    assert set(b) <= keys and len(keys) == len(stats.BADGES)


def test_rivalries_only_list_real_captures():
    g = _play([
        {"FRANCE": ["A PAR - BUR"], "GERMANY": ["A MUN - RUH"]},
        {"FRANCE": ["A BUR - MUN"], "GERMANY": ["A RUH S A BUR"]},
    ])
    out = stats.compute(engine.dump(g))
    assert out["rivalries"] == [{"power": "FRANCE", "other": "GERMANY", "taken": 1}]


def test_victory_badge_only_for_a_finished_solo():
    state = engine.dump(_play([{"FRANCE": ["A PAR - BUR"]}]))
    assert "victory" not in _badges(stats.compute(state, finished=True))  # a draw: no winner
    assert "victory" not in _badges(stats.compute(state, finished=False, winner="FRANCE"))
    assert _badges(stats.compute(state, finished=True, winner="FRANCE"))["victory"] == ["FRANCE"]
