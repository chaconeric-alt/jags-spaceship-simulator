"""Checks the trial rules (trial.py): off, they change nothing; on, each does what the page says and the combat log adds up."""
import collections, copy, os, sys
import numpy as np
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import app, engine as E, sheets, story, tactics as T, trial
from design import Problem

A = app.App()
B = trial.book(A.book)
CREW = {c["name"]: c for c in A.data()["crews"] + trial.CREWS}
ON = dict(trial=True)


def ship(name="Stock Pinnace", count=1, crew="Standard", goal="cripple", guns="", **gear):
    return dict(ship=name, count=count, crew=copy.deepcopy(trial.PILOT if name == trial.FIGHTER else CREW[crew]), goal=goal, orders={}, trial=dict(gear=gear, guns=guns))


def tell(a, b, ask=ON, many=60, change=None, orders=None):
    """Fights with every order picked at random, told step by step. Returns the steps, and checks that they add up and agree with the bulk run."""
    S, W, G, names, guns, forced = A.arrays(a, b, ask)
    if change: change(S, W, G)
    m = T.Match(S, W, G, forced, 1); rng = np.random.default_rng(1); plans = []
    for _ in range(10):
        p = m.start_plan()
        for g in range(m.n_groups):
            for order, values in m.opts[g].items(): p[g, :, order] = rng.choice(values, E.SITUATIONS)
        for order, v in (orders or {}).items(): p[0, :, order] = v
        plans.append(p)
    plans = np.stack(plans); steps = []; ends = collections.Counter()
    for f in range(many):
        t = story.Story(S, W, G, names, guns).tell(5 + f, plans[f % 10]); ends[t["result"]] += 1
        assert t["problems"] == []
        for s in t["steps"]:
            for r in s["rolls"]: assert r["total"] == r["dice"] + sum(v for _, v in r["mods"])
        steps += [dict(s, fight=f) for s in t["steps"]]
    wins, _, out = E.simulate(many, 5, S, W, plans, G)
    assert (ends[0] + ends[4], ends[1], ends[2], ends[3]) == tuple(wins[:4])
    return steps, out


def kinds(steps): return collections.Counter(s["k"] for s in steps)


# ---- off -----------------------------------------------------------------------
def test_off_the_trial_gear_is_ignored():
    asked = [ship(guns="burst", dark=True, shell=True, radar=True, link=True, depth=True, spread=True)], [ship("Stock Drekar", 3)]
    plain = [dict(q) for q in asked[0]], asked[1]
    for q in plain[0]: q.pop("trial")
    for x, y in zip(A.arrays(*asked, dict(surprise="catastrophic"))[:3], A.arrays(*plain, {})[:3]): assert np.array_equal(x, y)
    with pytest.raises(Problem): A.arrays([ship(trial.FIGHTER)], [ship()], {})


def test_no_ship_in_the_spreadsheet_has_a_trial_rule():
    crew = next(iter(A.book.crews))
    for name in A.book.ships:
        row, guns = A.book.ship(name, crew, 0, 0, 0, 0)
        assert not any(row[E.EVADE:]) and not any(any(g[E.W_SPREAD:]) for g in guns)
    G = A.book.settings(); assert not any(G[[E.G_FLANK, E.G_COLD, E.G_GREEN, E.G_STUN]])
    assert not set(trial.book(A.book).ships) - {trial.FIGHTER} - set(A.book.ships) and trial.FIGHTER not in A.book.ships


def test_the_same_fights_as_before_the_trial_rules():
    """Results of engine 1.14, from before any of this was added."""
    S, W, names, _ = A.book.battle([dict(Ship="Stock Karve", Side="A"), dict(Ship="Stock Karve x3", Side="B"), dict(Ship="Stock Karve x3", Side="B")])
    m = T.Match(S, W, A.book.settings(), None, 1); wins, _, out = E.simulate(2000, 5, S, W, m.start_plan()[None], m.G)
    assert (wins.tolist(), out.sum(0)[[E.O_SHOT, E.O_HIT, E.O_DEALT, E.O_BURN]].tolist()) == BEFORE


BEFORE = ([0, 14, 1986, 0, 0, 0, 0, 0, 0], [29755, 15644, 3510928, 0])


# ---- prices and set-up ------------------------------------------------------------
def test_prices_of_a_pinnace():
    s = B.ships["Stock Pinnace"]; price = lambda **want: sheets.num(trial.fit(B, s, want)["Total price"]) - sheets.num(s["Total price"])
    assert price(gear=dict(dark=True)) == 1500 and price(gear=dict(shell=True)) == 400 and price(gear=dict(radar=True)) == 300 and price(gear=dict(depth=True)) == 480
    assert price(gear=dict(link=True, spread=True)) == 0
    assert price(guns="burst") == 600 and price(guns="bloom") == -100 and price(guns="strange") == 2 * (2350 - 1500) and price(guns="grenade") == -100
    assert trial.gear_price(B, dict(s, **{"Stealth Hull": "Yes"}), "dark") == 500
    assert trial.gear_price(B, B.ships["Stock Drekar"], "shell") == 200 and trial.gear_price(B, B.ships["Stock Sloop"], "shell") == 800
    q = trial.offer(B, A.card)["prices"]["Stock Pinnace"]
    for k, p in q["gear"].items(): assert price(gear={k: True}) == p
    for k, p in q["guns"].items(): assert price(guns=k) == p


def test_weapons():
    w = {k: B.weapons[f"{v[0]} B"] for k, v in trial.WEAPONS.items()}
    assert [w[k]["Damage"] for k in ("burst", "bloom", "strange", "grenade")] == [160, 2400, 1031, 825]
    assert w["strange"]["Burn damage"] == 515 and w["grenade"]["Shots per battle"] == 6 and w["burst"]["Price"] == 1800
    assert "Burst cannon B" not in A.book.weapons


def test_bad_requests():
    for want in (dict(guns="nonsense"), "x"):
        with pytest.raises(Problem): trial.fit(B, B.ships["Stock Pinnace"], want)
    with pytest.raises(Problem): trial.fit(B, B.ships[trial.FIGHTER], dict(gear=dict(dark=True)))
    with pytest.raises(Problem): A.arrays([ship()], [ship()], dict(ON, surprise="nonsense"))


def test_works_with_a_spreadsheet_from_before_the_new_prices():
    old = sheets.Book(os.path.join(app.HERE, "docs", "rebalance", "Ships and Battle Setup, old rules.xlsx")); t = trial.book(old)
    out = trial.offer(t, lambda n, s: {}); name = next(iter(old.ships)); assert out["prices"][name]["gear"]["dark"] == 1500
    trial.fit(t, t.ships[name], dict(gear=dict(dark=True, shell=True)))


# ---- each rule, told step by step ---------------------------------------------------
def test_deep_stealth():
    steps, out = tell([ship(dark=True, crew="Trial: Elite")], [ship("Laser Pinnace")]); k = kinds(steps)
    assert k["dark"] > 50 and k["shown"] > 10 and out[0, E.O_DARK] == k["dark"] and out[1, E.O_DARK] == 0
    assert any("stay hidden" in s["h"] for s in steps if s["k"] == "hold")


def test_deep_stealth_drops_the_field_and_brings_it_back():
    def field(S, W, G): S[0, E.FIELD] = 90
    steps, _ = tell([ship(dark=True, crew="Trial: Elite")], [ship()], change=field); k = kinds(steps)
    assert k["raised"] > 10
    for s in steps:
        if s["k"] == "dark": assert s["ships"][0]["field"] == 0
        if s["k"] == "raised": assert 0 < s["ships"][0]["field"] <= 90


def test_two_unseen_rounds_are_enough_to_get_away():
    steps, _ = tell([ship(dark=True, crew="Trial: Elite", goal="escape")], [ship(crew="Trial: Everyday")], orders={E.P_SENSE: E.J_DARK, E.P_STYLE: 2})
    gone = [s for s in steps if s["k"] == "escape"]; assert sum("unseen" in s["h"] for s in gone) > 20
    for s in gone:
        if "unseen" in s["h"]: assert {q["r"] for q in steps if q["fight"] == s["fight"] and q["k"] == "dark" and q["s"] == 0} >= {s["r"] - 1, s["r"] - 2}


def test_missiles_lose_a_ship_their_launcher_cannot_see():
    def packs(S, W, G):
        S[1, E.MISSILES] = 8
        for w in np.flatnonzero(W[:, E.W_SHIP] == 1): W[w, E.W_LAUNCH] = 1; W[w, E.W_DMG] = 1000
    steps, _ = tell([ship(dark=True, crew="Trial: Elite")], [ship(crew="Trial: Everyday")], change=packs, orders={E.P_SENSE: E.J_DARK, E.P_STYLE: 1}, many=200)
    lost = 0; hidden = sees = None; inbound = lambda s, far: sum(m["target"] == 0 and (m["d"] > 0 or not far) for m in s["missiles"])
    for s in steps:
        if s["k"] == "round": hidden = sees = None
        if s["k"] == "sensors": sees = s["rolls"][0]["by"] if s["s"] == 1 else sees; hidden = -1 if s["s"] == 0 else hidden
        if s["k"] == "sensors" and s["s"] == 0: mine = s["rolls"][0]["by"]
        if s["k"] == "dark": hidden = mine; near = inbound(s, False) - inbound(s, True)
        if s["k"] == "lostlock": lost += 1; assert hidden >= 0 and sees < hidden       # only a launcher that cannot see the ship loses it
        if s["k"] == "bid" and hidden is not None and hidden >= 0 and sees is not None and sees < hidden: assert inbound(s, False) <= near      # and then it loses every missile still on its way
    assert lost > 5


def test_depth_charges_light_up_a_hidden_ship():
    steps, out = tell([ship(dark=True, crew="Trial: Elite")], [ship(depth=True)], orders={E.P_SENSE: E.J_DARK, E.P_STYLE: 2, E.P_RANGE: 3})
    assert kinds(steps)["charge"] == out[1, E.O_CHARGE] > 0 and any("depth charge" in s["lines"][0] for s in steps if s["k"] == "shown")


def test_polymer_shell():
    S = A.arrays([ship(shell=True)], [ship()], ON)[0]; assert S[0, E.BP] == S[1, E.BP] + S[0, E.DP] * 3 // 10
    steps, _ = tell([ship(shell=True)], [ship()]); assert kinds(steps)["shed"] > 5


def test_burst_cannon_and_spread_fire():
    steps, _ = tell([ship(guns="burst")], [ship(spread=True)])
    mods = collections.Counter(n for s in steps if s["k"] == "shot" for n, _ in s["rolls"][0]["mods"])
    assert mods["Bursts spread out"] and mods["Spread fire"]
    for s in steps:
        if s["k"] == "shot" and ("Spread fire", 3) in [tuple(m) for m in s["rolls"][0]["mods"]]: assert not any(n == "Aim" for n, _ in s["rolls"][0]["mods"])


def test_plasma_bloom_hits_everyone_in_the_tick():
    def packs(S, W, G):
        S[2:, E.MISSILES] = 6
        for w in np.flatnonzero(W[:, E.W_SHIP] >= 2): W[w, E.W_LAUNCH] = 1; W[w, E.W_DMG] = 200
    steps, _ = tell([ship(guns="bloom", count=2)], [ship("Stock Drekar", 4)], change=packs); k = kinds(steps)
    assert k["bloom"] > 20 and k["swept"] > 0
    runs = [[q["k"] for q in steps[i + 1:i + 12]] for i, s in enumerate(steps) if s["k"] == "bloom"]; assert any(r[:4].count("damage") == 2 for r in runs)


def test_strange_matter_burns_until_it_is_put_out():
    steps, _ = tell([ship(guns="strange")], [ship()]); k = kinds(steps); assert k["ignite"] > 5 and k["burning"] > 0 and k["fix"] > 0


def test_defense_radar():
    steps, _ = tell([ship(radar=True)], [ship(guns="strange"), ship(trial.FIGHTER)])
    for kind in ("intercept", "shot"): assert any("Defense radar" == n for s in steps if s["k"] == kind for n, _ in s["rolls"][0]["mods"])


def test_data_link():
    def fit(S, W, G): S[0, E.SUITE] = 1; S[0, E.ECM] = 2
    steps, _ = tell([ship(link=True), ship("Stock Drekar")], [ship()], change=fit); assert kinds(steps)["link"] > 5


def test_fighters():
    S = A.arrays([ship(trial.FIGHTER, 2)], [ship()], ON)[0]
    assert S[0, [E.DP, E.DR, E.PEN, E.MOVE, E.OFF, E.DEF, E.EVADE, E.FIGHTER, E.SOLO]].tolist() == [300, 10, 24, 5, 4, 4, 4, 1, 1] and S[2, E.EVADE] == 0
    steps, out = tell([ship(trial.FIGHTER, 3)], [ship()]); spent = collections.Counter()
    assert kinds(steps)["evade"] > 20 and out[:3, E.O_WRECK].sum() > 0
    for s in steps:
        if s["k"] == "evade": spent[s["fight"], s["s"]] += int(s["h"].split("spends ")[1].split()[0])
    assert max(spent.values()) <= 4


@pytest.mark.parametrize("key,start,rounds", [("surprised", 4, 1), ("major", 3, 1), ("critical", 2, 2), ("catastrophic", 1, 2)])
def test_surprise(key, start, rounds):
    def field(S, W, G): S[:, E.FIELD] = 50
    steps, _ = tell([ship(count=2)], [ship()], dict(ON, surprise=key), change=field)
    first = [s for s in steps if s["k"] == "round" and s["r"] == 1]; assert all("Side B is surprised" in s["lines"][-1] for s in first)
    assert first[0]["ships"][2]["pos"] == start and first[0]["ships"][1]["pos"] == (0 if key == "surprised" else 2 * start) and first[0]["ships"][2]["field"] == 0
    assert not any(s["k"] == "shot" and s["s"] == 2 and s["r"] <= rounds for s in steps) and any(s["k"] == "shot" and s["s"] == 2 and s["r"] == rounds + 1 for s in steps)
    assert any(s["k"] == "raised" and s["r"] == rounds + 1 for s in steps)


def test_surprise_helps_the_attacker():
    share = []
    for key, *_ in trial.SURPRISE:
        S, W, G, *_ = A.arrays([ship()], [ship()], dict(ON, surprise=key, start=6)); m = T.Match(S, W, G, None, 1)
        wins = E.simulate(3000, 1, S, W, m.start_plan()[None], G)[0]; share.append(wins[1] / 3000)
    assert share[4] > share[3] > share[1] > share[0] and share[2] > share[1]


def test_missile_rules_change_only_when_ticked():
    plain = A.arrays([ship()], [ship()], ON)[2]; off = A.arrays([ship()], [ship()], dict(ON, trial=False, tweaks=["screen", "siege"]))[2]
    assert plain[E.G_SCREEN] == off[E.G_SCREEN] == 4 and plain[E.G_MPEN] == off[E.G_MPEN] == 0
    for tick, bonus, penalty in ((["screen"], 0, 0), (["siege"], 4, -3), (["screen", "siege"], 0, -3)):
        G = A.arrays([ship()], [ship()], dict(ON, tweaks=tick))[2]; assert (G[E.G_SCREEN], G[E.G_MPEN]) == (bonus, penalty)
        assert (np.delete(G, [E.G_SCREEN, E.G_MPEN]) == np.delete(plain, [E.G_SCREEN, E.G_MPEN])).all()
    for bad in (["nothing"], "screen", [["screen"]], {"screen": 1}):
        with pytest.raises(Problem): A.arrays([ship()], [ship()], dict(ON, tweaks=bad))


def test_weaker_screens_stop_fewer_missiles():
    def fit(S, W, G):
        S[0, E.MISSILES] = 60; S[1, E.SCREEN] = 8; tubes = W[:, E.W_SHIP] == 0; W[tubes, E.W_LAUNCH] = E.TUBE_SLOW
    stopped = []
    for tick, bonus, penalty in (([], 4, 0), (["screen", "siege"], 0, -3)):
        tries = [r for s in tell([ship("Stock Clipper")], [ship("Stock Clipper")], dict(ON, tweaks=tick), change=fit)[0] if s["k"] == "screen" for r in s["rolls"]]
        assert len(tries) > 100; stopped.append(np.mean([r["ok"] for r in tries])); assert abs(stopped[-1] - np.mean(E.DICE + bonus + penalty >= 10)) < .1
    assert stopped[0] > .8 and stopped[1] < .4


def test_everything_at_once():
    everything = dict(dark=True, shell=True, radar=True, link=True, depth=True, spread=True)
    steps, _ = tell([ship(crew="Trial: Raiders", **everything), ship("Stock Schooner", guns="strange", **everything), ship(trial.FIGHTER, 2)],
                    [ship("Stock Drekar", 2, guns="bloom", crew="Trial: Expert", **everything), ship(guns="burst", goal="run", **everything)], dict(ON, surprise="critical"))
    assert len(kinds(steps)) > 25


def test_the_page_gets_the_trial_rules():
    q = A.data()["trial"]; assert q["fighter"]["price"] == 2500 and q["fighter"]["crew"]["alone"] and not q["fighter"]["problems"] and trial.FIGHTER not in [s["name"] for s in A.data()["ships"]]
    assert set(q["prices"]) == set(A.book.ships) and "spread" not in q["prices"]["Laser Pinnace"]["gear"] and "burst" in q["prices"]["Laser Pinnace"]["guns"]
    assert [x["key"] for x in q["tweaks"]] == ["screen", "siege"]
    m = T.Match(*A.arrays([ship(dark=True, spread=True, radar=True, link=True)], [ship()], ON)[:3], None, 1); p = m.start_plan(); p[0, :, [E.P_SPREAD, E.P_STYLE, E.P_GIVE, E.P_SENSE]] = np.array([[99], [1], [1], [E.J_DARK | E.J_RADAR]])
    text = T.describe(m.S, p, 0, [0]); assert all(w in text for w in ("spread fire", "hide the next", "share sensors", "Deep Stealth", "defense radar"))
