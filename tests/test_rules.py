"""Checks the engine against numbers printed in the rulebooks. Run: python -m pytest tests"""
import os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import engine as E
import story
import tactics as T

DUEL = np.array([  # The Last Minute and the Proxima Raider, Space Combat p. 3
    [0, 0, 5333, 0, 0, 30, 72, 3, 3, 3, 4, 2, 11, 4, 2, 4, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    [1, 1, 2667, 0, 0, 30, 72, 4, 4, 4, 4, 2, 10, 4, 2, 4, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0]], np.int64)
DUEL = np.pad(DUEL, ((0, 0), (0, len(E.SHIP) - DUEL.shape[1])))     # newer columns are all off at 0
DUEL[:, E.SENS_REA] = 10
GUNS = np.array([[i, 250, 1, 2, 250, 0, 0, 0, 0, 0] + [[2, 10, 4, 3], [2, 10, 3, 2]][i] for i in (0, 0, 1, 1)], np.int64)
GUNS = np.pad(GUNS, ((0, 0), (0, len(E.MOUNT) - GUNS.shape[1])))


def plan(a, b):
    p = np.zeros((2, E.SITUATIONS, len(E.PLAN)), np.int64); p[0, :, :len(a)] = a; p[1, :, :len(b)] = b      # orders left out are the first choice
    return p


def hit(w, i, t, ticks, off=0):
    z = np.zeros(2, np.int64)
    ew = np.zeros((2, len(E.X)), np.int64); ew[:, [E.X_SUITE, E.X_ECM]] = -99
    return E.to_hit(w, i, t, DUEL, GUNS, E.DEFAULT_SETTINGS, np.array([0, ticks]), z, np.array([off, 0]), z, z, ew, np.zeros((2, 4), np.int64), np.zeros((4, 3), np.int64), np.zeros(8, np.int64))


def test_worked_example_to_hit():
    # p. 6: the Raider's gunners roll at -1 at 1000 km
    assert hit(2, 1, 0, 1) == -1
    # p. 6: Bosco has +4 skill, -4 range eased to -1 by level 3, +1 offense; aiming adds 2 for +6
    assert hit(0, 0, 1, 1, off=1) + 2 == 6


def test_worked_example_damage():
    # p. 7: hit by 11 doubles to 22; with a damage roll of 10 that is 32 on the chart, x3 = 750
    assert E.PENT[32] * 250 == 750
    # Templeton: hit by 6 doubles to 12; 22 on the chart, x2 = 500
    assert E.PENT[22] * 250 == 500


def test_charts():
    assert (E.PENT[5], E.PENT[6], E.PENT[18], E.PENT[19], E.PENT[39], E.PENT[40]) == (1/3, .5, 1.3, 2, 4, 8)
    assert (E.IMP[11], E.IMP[12], E.IMP[20], E.IMP[21], E.IMP[30]) == (.8, .9, 1.3, 1.5, 2)


def test_armor_save():
    assert E.save_mod(16, 13) == 3          # vest v. .357, JAGS core p. 6
    assert E.save_mod(45, 31) == 3          # armored car v. .30-06
    assert E.save_mod(1000, 600) == 8       # RPG v. APC
    assert E.save_mod(72, 250) == -36       # standard armor never saves v. 20mm


def test_level_three_ignores_three():
    assert [E.eased(-p, 3) for p in (2, 3, 4)] == [0, 0, -1]
    assert E.eased(-4, 2) == -4 and E.eased(-8, 4) == -2 and E.eased(-2, 1) == -4


def test_maneuver_spending():
    # limit 3: three points at 1 SP, then 2 SP each, never past 6
    assert E.spend(5, 6, 3, 0) == (0, 4)
    assert E.spend(20, 6, 3, 0) == (11, 6)


def test_wounds():
    np.random.seed(1)
    # an undamaged ship shrugs off anything below a third of its DP
    assert all(E.wound_disruption(1000, 5333, 0, 2, np.zeros(8, np.int64)) == 0 for _ in range(500))
    seen = {E.wound_disruption(2000, 5333, 0, 2, np.zeros(8, np.int64)) for _ in range(5000)}
    assert seen == {0, 4, 8, 16, 20}


def test_same_seed_same_answer():
    p = plan([1, 0, 0, 1, 1, -10, E.NEVER, 0, 1], [1, 0, 0, 0, 1, -10, E.NEVER, 0, 1])[None]
    a = E.simulate(2000, 5, DUEL, GUNS, p, E.DEFAULT_SETTINGS); b = E.simulate(2000, 5, DUEL, GUNS, p, E.DEFAULT_SETTINGS)
    assert (a[0] == b[0]).all() and (a[2] == b[2]).all() and a[0][:4].sum() == 2000 and a[1].sum() == 2000


def test_mirror_match_is_even():
    S = DUEL[[0, 0]].copy(); S[1, E.SIDE] = 1; S[1, E.GROUP] = 1
    p = plan([1, 0, 0, 0, 1, -10, E.NEVER, 0, 1], [1, 0, 0, 0, 1, -10, E.NEVER, 0, 1])[None]
    W = GUNS.copy(); W[2:, E.W_GUN:] = W[:2, E.W_GUN:]
    w = E.simulate(40000, 3, S, W, p, E.DEFAULT_SETTINGS)[0]
    assert abs(w[1] - w[2]) / 40000 < 0.015


def test_runner_escapes_an_enemy_that_never_chases():
    S = DUEL.copy(); S[0, E.GOAL] = E.ESCAPE
    p = plan([30, 1, 0, 0, 1, -10, E.NEVER, 0, 1], [13, 1, 0, 0, 0, -10, E.NEVER, 0, 1])[None]
    w = E.simulate(2000, 3, S, GUNS, p, E.DEFAULT_SETTINGS)[0]
    assert w[1] == 2000 and w[4] == 2000


def test_recharging_gun_waits():
    W = GUNS.copy(); W[:, E.W_COOL] = 2; W[:, E.W_ROF] = 1
    p = plan([0, 0, 0, 0, 1, -10, E.NEVER, 0, 1], [0, 0, 0, 0, 1, -10, E.NEVER, 0, 1])
    log = E.new_log(20000)
    _, _, n, _ = E.fight(4, DUEL, W, p, E.DEFAULT_SETTINGS, np.zeros((2, len(E.OUT)), np.int64), log)
    fired = sorted({r for r, ev, a, *_ in log[:n] if ev == E.EV_SHOT and a == 0})
    assert len(fired) > 1 and all(b - a >= 3 for a, b in zip(fired, fired[1:]))


def test_better_gunner_wins_more():
    S = DUEL[[0, 0]].copy(); S[1, E.SIDE] = 1; S[1, E.GROUP] = 1
    W = GUNS.copy(); W[:, E.W_GUN] = 4; W[:, E.W_GUN_LV] = 2; W[0, E.W_GUN_LV] = 3
    p = plan([2, 0, 0, 0, 1, -10, E.NEVER, 0, 1], [2, 0, 0, 0, 1, -10, E.NEVER, 0, 1])[None]
    w = E.simulate(20000, 3, S, W, p, E.DEFAULT_SETTINGS)[0]
    assert w[1] > w[2] + 1000


def test_losing_ship_can_break_off():
    S = DUEL.copy(); S[1, E.GOAL] = E.CRIPPLE_OR_RUN
    p = plan([1, 0, 0, 0, 1, -10, E.NEVER, 0, 1], [1, 0, 0, 0, 1, -10, 33, 0, 1])[None]
    w, _, out = E.simulate(4000, 3, S, GUNS, p, E.DEFAULT_SETTINGS)
    assert out[1, E.O_RAN] > 1000 and w[3] == out[1, E.O_ESC]


# ---- rounds 2 and 3 ---------------------------------------------------------------
AIM_STOCK = [0, 0, 0, 0, 1, -10, E.NEVER, 0, 1]


def events(S, W, p, name, fights=60, G=E.DEFAULT_SETTINGS):
    """Every log row of one kind from many fights, as (fight, round, columns by name)."""
    rows = []
    for f in range(fights):
        log = E.new_log(20000)
        _, _, n, _ = E.fight(f, S, W, p, G, np.zeros((len(S), len(E.OUT)), np.int64), log)
        rows += [(f, int(r[0]), dict(zip(E.EVENTS[name].split(), r[2:].tolist()))) for r in log[:n] if r[1] == list(E.EVENTS).index(name)]
    return rows


def with_(S, **k):
    S = S.copy()
    for c, v in k.items(): S[:, E.SHIP.index(c)] = v
    return S


def test_ships_that_both_want_out_part():
    S = with_(DUEL, goal=E.CRIPPLE_OR_RUN); run = [1, 0, 0, 0, 1, -10, 0, 0, 1]
    w, length, out = E.simulate(500, 3, S, GUNS, plan(run, run)[None], E.DEFAULT_SETTINGS)
    assert w[3] == 500 and w[E.BY_AGREEMENT] == 500 and length[2] == 500      # they break off in round 1 and part in round 2


def test_expendables_are_counted():
    S = with_(DUEL, nitro=2, missiles=1, rockets=1); W = GUNS.copy(); W[1, E.W_LAUNCH] = 1; W[1, E.W_DMG] = 100; p = plan(AIM_STOCK, AIM_STOCK)
    out = E.simulate(60, 0, S, W, p[None], E.DEFAULT_SETTINGS)[2].sum(0)
    fired = [e["damage"] for _, _, e in events(S, W, p, "launch")]
    assert out[E.O_NITRO] == len(events(S, W, p, "nitro")) > 0 and out[E.O_LAUNCH] == len(fired) and out[E.O_ROCKET] == fired.count(500) > 0


def test_fuel_burns():
    S = with_(DUEL, dp=10**8)                          # nobody can be hurt, so it goes to the round limit
    G = E.DEFAULT_SETTINGS.copy(); G[E.G_MAX] = 25; G[E.G_ATTACK] = 1
    out = E.simulate(16, 3, S, GUNS, plan(AIM_STOCK, AIM_STOCK)[None], G)[2]
    assert (out[:, E.O_FUEL] == 32).all()              # rounds 11 and 21, as Space Combat p. 9 says
    burn = [30, 1, 0, 0, E.E_BURN, -10, E.NEVER, 0, 1]; S = with_(S, eng=20)
    out = E.simulate(16, 0, S, GUNS, plan(burn, AIM_STOCK)[None], G)[2]
    rows = [e for _, _, e in events(S, GUNS, plan(burn, AIM_STOCK), "pilot", 16, G) if e["ship"] == 0]
    assert all(e["move_sp"] == 8 for e in rows if e["burning"]) and any(e["burning"] for e in rows)
    assert out[0, E.O_FUEL] == 32 + sum(e["burning"] for e in rows)       # each burn is +8 for one round, and costs its own fuel


def runner(extra=0, eng=30, rounds=10):
    """A ship that nobody can hurt and that wants a Hard Burn every round, with what its engineer did in each of 64 fights."""
    S = with_(DUEL, dp=10**8); S[0, E.ENG] = eng; S[0, E.EXTRA_FUEL] = extra; G = E.DEFAULT_SETTINGS.copy(); G[E.G_MAX] = rounds; G[E.G_ATTACK] = 1
    return S, G, plan([500, 1, 0, 0, E.E_BURN, -10, E.NEVER, 0, E.NEVER], AIM_STOCK)


def test_captains_keep_to_three_hard_burns_unless_desperate():
    for extra in (0, 2):
        S, G, p = runner(extra); out = E.simulate(64, 0, S, GUNS, p[None], G)[2]
        assert out[0, E.O_BURN] == out[0, E.O_FUEL] == 64 * (3 + extra) and out[0, E.O_PUSH] == out[0, E.O_DRY] == 0      # each burn of extra fuel allows one more
        G[E.G_DESPERATE] = 0; out = E.simulate(64, 0, S, GUNS, p[None], G)[2]       # now every captain is desperate from the start
        assert out[0, E.O_BURN] == 64 * min(9 + extra, 10) and out[0, E.O_PUSH] == 64 and out[0, E.O_DRY] == (64 if extra == 0 else 0)
    S, G, p = runner(); S[0, E.DP] = 3000; S[1, E.DP] = 10**8; G[E.G_MAX] = 30; pushed = 0      # and a captain who is losing goes on past three
    for f in range(40):
        log = E.new_log(20000); out = np.zeros((2, len(E.OUT)), np.int64); _, _, n, _ = E.fight(f, S, GUNS, p, G, out, log); lost = before = kept = 0
        for L in log[:n]:
            e = dict(zip(E.EVENTS[list(E.EVENTS)[L[1]]].split(), L[2:]))
            if L[1] == E.EV_STATE and e["ship"] == 0: assert e["fuel"] == 9 - before - kept; lost = e["dp_lost"]
            if L[1] == E.EV_FUEL and e["ship"] == 0 and not e["out"]: kept += 1
            if L[1] == E.EV_ENGINEER and e["ship"] == 0:
                if e["burns"] > before and e["burns"] > 3: assert 100 * lost >= 33 * 3000 or e["before"] >= 4; pushed += 1
                assert e["burns"] <= 9; before = e["burns"]
    assert pushed > 5


def test_a_ship_with_no_fuel_left_drifts():
    S, G, p = runner(rounds=40); G[E.G_DESPERATE] = 0
    w, length, out = E.simulate(64, 0, S, GUNS, p[None], G); assert w[2] == 64 and length[11] == 64 and out[0, E.O_SURV] == 0      # nine burns by round 9, and round 11 needs another
    t = story.Story(S, GUNS, G, ["A", "B"], [""] * 4).tell(1, p); heads = [s["h"] for s in t["steps"]]
    assert t["problems"] == [] and "A has run out of fuel and drifts. It is out of the fight" in heads and any("Hard Burn 9 of this fight, 0 fuel left. Only a desperate captain makes more than 3." in x for s in t["steps"] for x in s["lines"])
    G[E.G_DRY] = 0; assert E.simulate(64, 0, S, GUNS, p[None], G)[1][40] == 64


def test_hard_burns_are_kept_for_chases():
    S, G, p = runner(); G[E.G_ATTACK] = 0; burns = lambda: E.simulate(64, 0, S, GUNS, p[None], G)[2][0, E.O_BURN]
    assert burns() == 0 and E.E_BURN not in T.Match(S, GUNS, G).opts[0][E.P_ENG]                # an even fight
    for i in (0, 1):                                       # getting away, and after an enemy who is
        S, _, p = runner(); S[i, E.GOAL] = E.ESCAPE; assert burns() > 64 and all(E.E_BURN in o[E.P_ENG] for o in T.Match(S, GUNS, G).opts)
    S, _, p = runner(); S[1, E.GOAL] = E.CRIPPLE_OR_RUN; p[1, :, E.P_RUN] = 1; S[1, E.DP] = 2667; S[0, E.PILOT] = 0; p[0, :, E.P_RANGE] = 0; assert burns() > 0      # once it breaks off


def test_captains_may_choose_a_hard_burn():
    S = with_(DUEL); o = T.options(S, GUNS, 0); assert E.E_BURN in o[E.P_ENG] and len(o[E.P_BURN]) == len(E.BURN_AT)
    S[0, E.STATION] = 1; o = T.options(S, GUNS, 0); assert E.E_BURN not in o[E.P_ENG] and o[E.P_BURN] == [0]
    for k, at in enumerate(E.BURN_AT):                     # 6 ticks from the enemy and wanting 0
        S, G, p = runner(rounds=1); p[0, :, E.P_RANGE] = 0; p[0, :, E.P_BURN] = k; G[E.G_START] = 6
        assert (E.simulate(16, 0, S, GUNS, p[None], G)[2][0, E.O_BURN] > 0) == (at <= 6)


def test_overrun_lets_both_ships_fire():
    # the runner starts beyond a blockading ship's tick and must pass it to reach its real target
    S = np.concatenate([DUEL[:1], DUEL[1:], DUEL[1:]]); S[2, E.GROUP] = 2
    W = np.concatenate([GUNS, GUNS[2:]]); W[4:, E.W_SHIP] = 2
    p = np.zeros((3, E.SITUATIONS, len(E.PLAN)), np.int64); p[0, :, :9] = AIM_STOCK; p[1, :, :9] = [1] + AIM_STOCK[1:]; p[2, :, :9] = [6] + AIM_STOCK[1:]
    seen = events(S, W, p, "overrun", 300)
    assert seen and all(0 <= e["range"] <= 5 for _, _, e in seen)
    shots = events(S, W, p, "shot", 300); held = events(S, W, p, "hold", 300)
    f, r, e = seen[0]
    assert any((x[0], x[1]) == (f, r) and x[2]["km"] == e["range"] * 100 for x in shots)
    assert any(x[2]["reason"] == E.H_PASSED for x in held)                    # those guns stay silent in the fire phase
    fired = {}
    for f, r, e in shots: fired[f, r, e["gun"]] = fired.get((f, r, e["gun"]), 0) + 1
    assert max(fired.values()) <= 2


def test_one_person_crew_shares_rea():
    S = with_(DUEL, solo=1, pilot_rea=15, eng_lv=0); p = plan(AIM_STOCK, AIM_STOCK); p[0, :, E.P_SOLO] = E.DODGE_FIRST
    spent = {}
    for f, r, e in events(S, GUNS, p, "shot"): spent[f, r, e["ship"]] = spent.get((f, r, e["ship"]), 0) + (2 if e["aim"] else 1)
    for f, r, e in events(S, GUNS, p, "dodge"): spent[f, r, e["ship"]] = spent.get((f, r, e["ship"]), 0) + 1
    assert max(spent.values()) == 2                    # 15 REA, less 5 to fly, leaves two 5 REA actions


def test_disruption_makes_boosting_harder_but_not_repairs():
    p = plan([0, 0, 0, 0, 1, -10, E.NEVER, 0, E.NEVER], AIM_STOCK)
    rows = [e for _, _, e in events(DUEL, GUNS, p, "engineer")]
    assert all(e["margin"] == e["dice"] + e["bonus"] - 10 - (0 if e["repairing"] else e["before"]) for e in rows)
    assert any(e["before"] and not e["repairing"] for e in rows) and any(e["repairing"] for e in rows)


def test_each_success_point_repairs_one():
    for level in (1, 3, 4):
        S = DUEL.copy(); S[:, E.ENG] = 6; S[:, E.ENG_LV] = level
        rows = [e for _, _, e in events(S, GUNS, plan(AIM_STOCK, AIM_STOCK), "engineer") if e["repairing"]]
        assert any(e["fixed"] > 7 for e in rows)            # past what a Damage Control rating used to allow
        assert all(e["fixed"] == min(max(0, e["margin"]), e["fixed"] + e["dis"]) for e in rows)


def test_assistant_repairs_by_level_or_adds_level():
    S = with_(DUEL, asst=4, asst_lv=2, flywheel=1); fly = [0, 0, 0, 0, E.E_FLY, -10, E.NEVER, 0, 1]
    rows = [e for _, _, e in events(S, GUNS, plan(fly, fly), "assistant")]
    assert all(e["repaired"] <= 2 and (e["margin"] >= 0 or e["repaired"] == 0) for e in rows)
    assert any(e["repaired"] == 2 for e in rows)
    assert any(e["assist"] == 2 for _, _, e in events(S, GUNS, plan(fly, fly), "engineer"))


def test_captain_adds_their_level_to_one_roll():
    for bonus, level in ((2, 2), (10, 2), (2, 3), (10, 3)):       # a high skill succeeds more often, and adds no more
        rows = [e for _, _, e in events(with_(DUEL, capt=bonus, capt_lv=level), GUNS, plan(AIM_STOCK, AIM_STOCK), "captain")]
        assert all(e["lent"] == (level if e["margin"] >= 0 else 0) for e in rows) and any(e["lent"] for e in rows)
    assert not list(events(with_(DUEL, capt=10, capt_lv=0), GUNS, plan(AIM_STOCK, AIM_STOCK), "captain"))
    for helps, event in ((E.TO_PILOT, "pilot"), (E.TO_ENGINEER, "engineer"), (E.TO_GUNNER, "shot")):
        S = with_(DUEL, capt=4, capt_lv=2); p = plan(AIM_STOCK, AIM_STOCK); p[:, :, E.P_CAPT] = helps
        lent = {(f, r, e["ship"]): e["lent"] for f, r, e in events(S, GUNS, p, "captain")}
        got = {}
        for f, r, e in events(S, GUNS, p, event):
            if e["lent"]: assert (f, r, e["ship"]) not in got and e["lent"] == lent[f, r, e["ship"]]; got[f, r, e["ship"]] = 1
        assert got


def test_one_shot_gun_fires_once():
    W = GUNS.copy(); W[:, E.W_AMMO] = 1
    per = {}
    for f, r, e in events(DUEL, W, plan(AIM_STOCK, AIM_STOCK), "shot"): per[f, e["gun"]] = per.get((f, e["gun"]), 0) + 1
    assert set(per.values()) == {1}


def test_flywheel_levels():
    # Space Combat p. 32: levels at 10, 25, 46 and 66 points, each worth +2 on a boost, and no boost while charging
    assert [E.flywheel_level(n) for n in (0, 9, 10, 24, 25, 45, 46, 65, 66, 200)] == [0, 0, 1, 1, 2, 2, 3, 3, 4, 4]
    S = with_(DUEL, flywheel=1); p = plan(AIM_STOCK, AIM_STOCK); p[0, :, E.P_ENG] = E.E_FLY; p[1, :, E.P_ENG] = E.E_FLY2; seen = set()
    for f, r, e in events(S, GUNS, p, "engineer"):
        if e["repairing"] or e["margin"] < 0: continue
        if e["order"] == E.E_FLY: assert e["gained"] == 0
        else: assert e["order"] == E.E_BOOST and e["gained"] == 2 + 2 * E.flywheel_level(e["fly"]) and e["fly"] >= (10, 25)[e["ship"]]; seen.add(e["ship"])
    assert 0 in seen


def test_missile_orders_and_flares():
    S = with_(DUEL, missiles=2, rockets=2, flares=1); W = GUNS.copy(); W[[1, 3], E.W_LAUNCH] = 1; W[[1, 3], E.W_DMG] = 100
    hold = plan(AIM_STOCK, AIM_STOCK); hold[:, :, E.P_LAUNCH] = E.HOLD
    assert not events(S, W, hold, "launch")
    small = plan(AIM_STOCK, AIM_STOCK); small[:, :, E.P_LAUNCH] = E.ROCKETS_FIRST
    first = {}
    for f, r, e in events(S, W, small, "launch"): first.setdefault((f, e["ship"]), e["damage"])
    assert set(first.values()) == {500}
    flares = [e for _, _, e in events(S, W, plan(AIM_STOCK, AIM_STOCK), "flare")]
    assert flares and all(e["margin"] == e["dice"] + e["bonus"] + 8 + e["eased"] - 10 and e["need"] == 4 for e in flares)


def test_missile_that_runs_dry_blasts_its_target():
    S = with_(DUEL, missiles=4); W = GUNS.copy(); W[1, E.W_LAUNCH] = 1; W[1, E.W_DMG] = 100
    G = E.DEFAULT_SETTINGS.copy(); G[E.G_MOFF] = -50; G[E.G_MFUEL] = 3        # a missile that can never close the last kilometers
    p = plan(AIM_STOCK, AIM_STOCK); p[:, :, E.P_PD] = 10**9
    got = [e["result"] for _, _, e in events(S, W, p, "missile", G=G)]
    assert E.M_BLAST in got and E.M_HIT not in got
    assert {e["base"] for _, _, e in events(S, W, p, "damage", G=G) if e["gun"] < 0} == {500}


# ---- round 4: electronic warfare ----------------------------------------------------
def watching(jobs, a=AIM_STOCK, b=AIM_STOCK):
    p = plan(a, b); p[:, :, E.P_SENSE] = jobs
    return p


def test_each_sensor_job_costs_rea():
    S = with_(DUEL, suite=1, ecm=1, jammer=1, decoys=5)
    cost = lambda e: sum(c for j, c in ((E.J_SUITE, 8), (E.J_ECM, 8), (E.J_JAM, 5), (E.J_DECOY, 5)) if e["jobs"] & j)
    for rea, most in ((4, 0), (5, 1), (10, 2), (15, 2), (16, 2), (18, 3), (26, 4)):
        rows = [e for _, _, e in events(with_(S, sens_rea=rea), GUNS, watching(15), "sensors")]
        assert max(bin(e["jobs"]).count("1") for e in rows) <= most and max(map(cost, rows)) <= rea and (rea < 5 or max(map(cost, rows)) > 0)
    assert all(e["jobs"] == E.J_JAM for _, _, e in events(S, GUNS, watching(E.J_JAM), "sensors"))


def test_a_lone_pilot_gives_up_shots_for_sensor_work():
    S = with_(DUEL, solo=1, pilot_rea=20, eng_lv=0, ecm=1); spent = {}
    for name in ("shot", "dodge"):
        for f, r, e in events(S, GUNS, watching(E.J_ECM), name): spent[f, r, e["ship"]] = spent.get((f, r, e["ship"]), 0) + (2 if e.get("aim") else 1)
    assert max(spent.values()) == 1


def test_ecm_and_suite_only_work_when_run():
    S = with_(DUEL, ecm=2, suite=1, sens_rea=16); far = [2] + AIM_STOCK[1:]
    off = [e for _, _, e in events(S, GUNS, watching(0, far, far), "shot")]; on = [e for _, _, e in events(S, GUNS, watching(3, far, far), "shot")]
    assert all(e["ecm"] == 0 and e["suite"] == 0 for e in off) and any(e["ecm"] == -2 for e in on) and any(e["suite"] == 2 for e in on)


def test_jammer_takes_two_a_level_from_enemy_sensors():
    S = DUEL.copy(); S[0, E.JAMMER] = 2; seen = set()
    rows = events(S, GUNS, watching(E.J_JAM), "sensors"); jammer = {(f, r): e for f, r, e in rows if e["ship"] == 0}
    for f, r, e in rows:
        if e["ship"] == 0: assert e["jam"] == 0; continue
        works = (f, r) in jammer and jammer[f, r]["margin"] >= 0
        assert e["jam"] == (4 if works else 0) and e["margin"] == e["dice"] + 4 - e["dis"] - e["jam"] - 10; seen.add(works)
    assert seen == {True, False}


def test_level_3_operators_ignore_jammers():
    p = watching(E.J_JAM)
    for level, jams in ((1, True), (2, True), (3, False), (4, False)):
        S = DUEL.copy(); S[0, E.JAMMER] = 3; S[1, E.SENS_LV] = level
        rows = [e for _, _, e in events(S, GUNS, p, "sensors") if e["ship"] == 1]
        assert {e["jam"] for e in rows} == ({0, 6} if jams else {0})


def test_decoy_takes_half_the_hits_on_a_die_roll():
    S = with_(DUEL, dp=10**8); S[0, E.DECOYS] = 99; S[0, E.SENS] = 20; G = E.DEFAULT_SETTINGS.copy(); G[E.G_MAX] = 20      # nobody is hurt, and the decoys always work
    p = watching(E.J_DECOY); shots = [e for _, _, e in events(S, GUNS, p, "shot", G=G) if e["target"] == 0]; fooled = [e for _, _, e in events(S, GUNS, p, "decoyed", G=G)]
    assert {e["ship"] for e in fooled} == {0} and any(e["gone"] for e in fooled) and any(not e["gone"] for e in fooled)
    assert all(e["gone"] == (e["die"] <= 3) for e in fooled) and {e["die"] for e in fooled} == set(range(1, 7))
    assert .4 < sum(e["gone"] for e in fooled) / len(fooled) < .6 and len(fooled) <= sum(e["margin"] >= 0 for e in shots)      # only hits need the roll
    out = E.simulate(60, 0, S, GUNS, p[None], G)[2]; launched = [e for _, _, e in events(S, GUNS, p, "sensors", G=G) if e["jobs"] & E.J_DECOY]
    assert out[0, E.O_DECOY] == len(launched) > 60


def test_stealth_hull_needs_a_lock():
    S = DUEL.copy(); S[0, E.STEALTH] = 1; S[:, E.MISSILES] = 2; W = GUNS.copy(); W[3, E.W_LAUNCH] = 1; W[3, E.W_DMG] = 100; far = [2] + AIM_STOCK[1:]; p = plan(far, far)
    sensed = {(f, r, e["ship"]): e["margin"] for f, r, e in events(S, W, p, "sensors")}; seen = set()
    for f, r, e in events(S, W, p, "shot"):
        hidden = e["target"] == 0 and e["km"] >= 1000 and sensed[f, r, e["ship"]] < 4
        assert e["hide"] == (-3 if hidden else 0); seen.add(hidden)
    assert seen == {True, False}
    assert all(sensed[f, r, 1] >= 4 for f, r, e in events(S, W, p, "launch") if e["distance"] > 0)
    assert any(e["reason"] == E.H_LOCK for _, _, e in events(S, W, p, "hold"))
    burn = [13, 0, 0, 0, E.E_BURN] + AIM_STOCK[5:]; S[0, E.ENG] = 30; G = E.DEFAULT_SETTINGS.copy(); G[E.G_ATTACK] = 1      # a ship that is burning is always seen
    lit = {(f, r) for f, r, e in events(S, GUNS, plan(burn, far), "pilot", 60, G) if e["ship"] == 0 and e["burning"]}
    assert lit and all(e["hide"] == 0 for f, r, e in events(S, GUNS, plan(burn, far), "shot", 60, G) if (f, r) in lit)


def test_ecm_can_blind_a_missile():
    S = with_(DUEL, missiles=4); S[0, E.ECM] = 1; W = GUNS.copy(); W[3, E.W_LAUNCH] = 1; W[3, E.W_DMG] = 100; p = watching(0); p[:, :, E.P_PD] = 10**9
    tries = events(S, W, p, "softkill"); per = {}
    assert tries and all(e["ship"] == 0 and e["need"] == 4 and e["margin"] == e["dice"] + e["bonus"] - 4 - e["dis"] - 10 for _, _, e in tries)
    for f, r, e in tries: per[f, r] = per.get((f, r), 0) + 1
    assert max(per.values()) <= 2
    out = E.simulate(60, 0, S, W, p[None], E.DEFAULT_SETTINGS)[2]; assert out[0, E.O_SOFT] == sum(e["margin"] >= 4 for _, _, e in tries)
    p[:, :, E.P_SENSE] = E.J_ECM; per = {}; S[:, E.SENS_REA] = 13
    for f, r, e in events(S, W, p, "softkill"): per[f, r] = per.get((f, r), 0) + 1
    assert max(per.values()) == 1                                    # running ECM against guns takes 8 of the operator's 13 REA


# ---- round 5: resisted attacks ------------------------------------------------------
def share(effect, intensity, worst=1, S=DUEL, t=0, bp=0, n=20000):
    """How often a hit has at least this bad an effect."""
    tr = np.zeros(8, np.int64); b = np.array([bp, bp])
    return sum(E.resist(t, effect, intensity, S, E.DEFAULT_SETTINGS, b, tr) >= worst for _ in range(n)) / n


def armed(effect, intensity=9000, reach=0, km=1000):
    """The Last Minute's first gun, made into a resisted attack."""
    W = GUNS.copy(); W[0, [E.W_EFFECT, E.W_INT, E.W_REACH, E.W_KM, E.W_ROF, E.W_GUN]] = effect, intensity, reach, km, 1, 8
    return W


LASTING = [1, 0, 0, 0, 1, -10, E.NEVER, 0, 1]
TOUGH = with_(DUEL, dp=10**6)                    # nobody is knocked out, so effects can be watched for a whole fight
SHORT = E.DEFAULT_SETTINGS.copy(); SHORT[E.G_MAX] = 15


def test_intensity_against_resistance():
    # the table in the requirements document: how often a hit on a Pinnace has any effect
    for intensity, want in ((4000, .16), (5333, .44), (8000, .90)): assert abs(share(E.R_HEAVY, intensity) - want) < .015
    assert abs(share(E.R_HEAVY, 5333, bp=1067) - .24) < .015                       # Buffer Points count
    assert abs(share(E.R_HEAVY, 8000, 4) - .10) < .015                             # the worst result, failing by 10
    armor = with_(DUEL, dr=500, pen=5000, field=9000); assert abs(share(E.R_HEAVY, 5333, S=armor) - .44) < .015
    assert share(E.R_HEAVY, 0) == 0


def test_protection_covers_one_family():
    for column, effects in ((E.FIREWALL, (1, 2)), (E.SLICK, (3, 4)), (E.SHIELDING, (5, 6, 7))):
        S = DUEL.copy(); S[0, column] = 1; S[0, E.SENS] = 2; T = DUEL.copy(); T[0, E.SENS] = 2
        for k in range(1, 8): assert (share(k, 8000, S=S, n=4000) < share(k, 8000, S=T, n=4000) - .3) == (k in effects)
    S = DUEL.copy(); S[0, E.SENS] = 6; assert share(E.R_SYSTEMS, 5333, S=S) < share(E.R_TRACTOR, 5333, S=S) - .2      # a sensor operator fights off a virus


def test_held_ship_cannot_move_as_the_table_says():
    p = plan(LASTING, [30, 1, 0, 0, 1, -10, E.NEVER, 0, 1]); p[1, :, E.P_FREE] = E.NEVER_FREE; levels = set()
    W = armed(E.R_TRACTOR, 10**6 + 330000, 3000)
    held = {(f, r): e for f, r, e in events(TOUGH, W, p, "held", G=SHORT)}
    for f, r, e in events(TOUGH, W, p, "tick", G=SHORT):
        if e["ship"] != 1 or (f, r) not in held: continue
        level = held[f, r]["level"]; levels.add(level)
        assert level < 3 and (level < 2 or e["cost"] == 2)                         # stopped at Critical, and dearer at Major
    for f, r, e in events(TOUGH, W, p, "allocate", G=SHORT):
        if e["ship"] == 1 and (f, r) in held:
            level = held[f, r]["level"]; levels.add(level)
            if level == 3: assert e["offense"] <= 7 and e["defense"] <= 7           # 5 past half of its limits of 4
            if level == 4: assert e["offense"] == e["defense"] == 0
            if level >= 2: assert e["far"] == 0
    assert levels == {1, 2, 3, 4}


def test_harpoon_ties_both_ships_until_cut():
    W = armed(E.R_HARPOON, 10**6 + 330000, 900); W[0, E.W_AMMO] = 2
    for runner in (0, 1):
        away = [30, 1, 0, 0, 1, -10, E.NEVER, 0, 1]; stay = [0] + LASTING[1:]
        p = plan(away if runner == 0 else stay, away if runner == 1 else stay); p[1, :, E.P_FREE] = E.NEVER_FREE
        S = TOUGH.copy(); G = SHORT.copy(); G[E.G_START] = 0; got = {}
        for f, r, e in events(S, W, p, "resist", G=G):
            assert e["effect"] == E.R_HARPOON
            if e["level"]: got.setdefault(f, r)
        gaps = {(f, r): e["distance"] for f, r, e in events(S, W, p, "situation", G=G)}
        assert got and all(d == 0 for (f, r), d in gaps.items() if f in got and r > got[f])
    assert all(e["km"] <= 900 for _, _, e in events(TOUGH, W, plan(LASTING, LASTING), "shot") if e["gun"] == 0)
    assert any(e["reason"] == E.H_REACH for _, _, e in events(TOUGH, W, plan(LASTING, LASTING), "hold", G=SHORT))


def test_tractor_beam_lets_go_out_of_reach():
    log = E.new_log(9); W = armed(E.R_TRACTOR, reach=3000)
    def still(ticks, state=0, weak=0, W=W):
        fx = np.zeros((2, 4), np.int64); fx[1, E.F_GRIP] = 2; fx[1, E.F_BY] = 1; mfx = np.zeros((4, 3), np.int64); mfx[0, E.M_WEAK] = weak
        E.let_go(1, W, np.array([0, ticks]), np.array([state, 0]), fx, mfx, log, np.zeros(1, np.int64), True)
        return fx[1].tolist() == [0, 2, 1, 0]
    assert still(0) and still(3) and not still(4) and not still(1, state=1) and not still(1, weak=4) and still(1, weak=3)
    assert still(4, weak=4, W=armed(E.R_HARPOON, reach=900))                        # a cable stays on until it is cut


def test_breaking_free_takes_the_engineer():
    W = armed(E.R_TRACTOR, 10**6 + 330000, 3000); p = plan(LASTING, LASTING)
    tries = events(TOUGH, W, p, "free", G=SHORT); worked = {(f, r) for f, r, e in events(TOUGH, W, p, "engineer", G=SHORT) if e["ship"] == 1}
    assert tries and all(e["ship"] == 1 and (f, r) not in worked for f, r, e in tries)
    for _, _, e in tries: assert e["left"] == (max(0, e["level"] - 1 - e["margin"] // 3) if e["margin"] >= 0 else e["level"])
    p[1, :, E.P_FREE] = E.NEVER_FREE; assert not events(TOUGH, W, p, "free", G=SHORT)


def test_virus_is_a_penalty_until_the_operator_clears_it():
    W = armed(E.R_SYSTEMS, 10**6 + 330000); p = plan(LASTING, LASTING)
    assert not events(TOUGH, W, p, "purge", G=SHORT)                               # nobody was told to
    sick = {}; dis = {}
    for f, r, e in events(TOUGH, W, p, "state", G=SHORT):                          # the first of a round, as the last one has a closing entry too
        if e["ship"] == 1: sick.setdefault((f, r), e["virus"]); dis.setdefault((f, r), e["dis"])
    assert max(sick.values()) >= 2
    for f, r, e in events(TOUGH, W, p, "engineer", G=SHORT):
        if e["ship"] == 1 and not e["repairing"]: assert e["before"] == dis[f, r] + sick[f, r]
    p[1, :, E.P_SENSE] = E.J_PURGE
    assert all(e["ship"] == 1 for _, _, e in events(TOUGH, W, p, "purge", G=SHORT)) and events(TOUGH, W, p, "purge", G=SHORT)


def test_emp_weakens_then_stops_a_gun():
    W = armed(E.R_GUNS, 10**6 + 500000); p = plan(LASTING, LASTING); p[1, :, E.P_FREE] = E.NEVER_FREE; G = SHORT; seen = set()
    hits = {}
    for f, r, e in events(TOUGH, W, p, "resist", G=G): hits.setdefault(f, []).append((r, e["struck"], e["level"]))
    for f, r, e in events(TOUGH, W, p, "damage", G=G):
        if e["ship"] == 1: assert e["base"] in (250, 187, 125, 62); seen.add(e["base"])
    assert len(seen) >= 3
    down = {}
    for f, rows in hits.items():
        for r, w, level in rows:
            if level == 4 and w >= 0: down.setdefault((f, w), r)
    assert down and not [1 for f, r, e in events(TOUGH, W, p, "shot", G=G) if (f, e["gun"]) in down and r > down[f, e["gun"]]]


def test_sensor_emp_and_heavy_emp():
    p = plan([2] + LASTING[1:], [2] + LASTING[1:]); p[1, :, E.P_FREE] = E.NEVER_FREE; W = armed(E.R_BLIND, 10**6 + 500000)
    blur = {e["blur"] for _, _, e in events(TOUGH, W, p, "shot", G=SHORT) if e["ship"] == 1 and e["km"] >= 1000}; assert blur >= {0, -1, -2} and min(blur) >= -4
    rows = events(DUEL, armed(E.R_HEAVY, 4500), plan(LASTING, LASTING), "resist"); assert any(e["level"] for _, _, e in rows)
    assert all((e["level"] == 4) <= (e["state"] == 1) for _, _, e in rows) and all(e["dis"] >= 4 * e["level"] for _, _, e in rows)


def test_parasite_missile_disrupts_instead_of_damaging():
    S = DUEL.copy(); S[0, E.PARASITES] = 2; W = GUNS.copy(); W[1, E.W_LAUNCH] = 1; W[1, E.W_DMG] = 100; p = plan(LASTING, LASTING); p[:, :, E.P_PD] = 10**9
    rows = events(S, W, p, "resist"); assert rows and all(e["gun"] == -1 and e["effect"] == E.R_HEAVY and e["intensity"] == 4000 for _, _, e in rows)
    assert not [e for _, _, e in events(S, W, p, "damage") if e["gun"] < 0] and all(e["parasite"] == 1 for _, _, e in events(S, W, p, "launch"))


# ---- the December 2026 space combat book ----------------------------------------------
def test_damage_table_for_badly_hurt_ships():
    # p. 20: at Critical Structural Damage a hit for a third of DP is a Critical roll; from Major on, every roll takes -2
    tr = np.zeros(8, np.int64)
    for hit_, taken, row in ((100, 6000, 1), (2000, 6000, 2), (6000, 6000, 2), (100, 11000, 2), (2000, 11000, 3), (100, 2000, 1), (6000, 2000, 2)):
        E.wound_disruption(hit_, 5333, taken, 2, tr); assert tr[2] == row and tr[4] == tr[3] + 2 - 10 - (2 if taken >= 5333 else 0)


def test_gunner_level_eases_defense_too():
    ew = np.zeros((2, len(E.X)), np.int64); ew[:, [E.X_SUITE, E.X_ECM]] = -99; z = np.zeros(2, np.int64)
    aim = lambda w, i, d: E.to_hit(w, i, 1 - i, DUEL, GUNS, E.DEFAULT_SETTINGS, z + [0, 1], z, z, z + d, z, ew, np.zeros((2, 4), np.int64), np.zeros((4, 3), np.int64), np.zeros(8, np.int64))
    W = GUNS.copy()
    assert aim(0, 0, 0) == 4 - 1 and aim(0, 0, 2) == 4 - 3                       # range 4 and Defense 2, less 3 for level 3
    assert aim(2, 1, 2) == 3 - 4 - 2
    near = lambda d: E.to_hit(0, 0, 1, DUEL, GUNS, E.DEFAULT_SETTINGS, z, z, z, z + d, z, ew, np.zeros((2, 4), np.int64), np.zeros((4, 3), np.int64), np.zeros(8, np.int64))
    assert near(3) == 3                                                          # Defense 3 also opens the range to 300 km, for another -1


def test_engine_points_buy_offense_and_nothing_goes_past_the_limit_by_more_than_five():
    S = with_(DUEL, pilot=30, eng=30); p = plan([0, 0, 0, 0, 1, -10, E.NEVER, 0, 1], [0, 1, 0, 0, 1, -10, E.NEVER, 0, 1])
    rows = [e for _, _, e in events(S, GUNS, p, "allocate")]; assert max(e["offense"] for e in rows if e["ship"] == 0) == 8 and max(e["defense"] for e in rows if e["ship"] == 1) == 9
    moved = {}
    for f, r, e in events(S, GUNS, plan([30, 1, 0, 0, 1, -10, E.NEVER, 0, 1], AIM_STOCK), "tick"): moved[f, r, e["ship"]] = moved.get((f, r, e["ship"]), 0) + 1
    assert max(v for (f, r, i), v in moved.items() if i == 0) == 3 + 5 and max(v for (f, r, i), v in moved.items() if i == 1) == 4 + 5
    S = with_(DUEL, pilot=-30, eng=30, eng_lv=3); S[:, E.PILOT_LV] = 2                # a pilot who makes nothing still has the engineer's points
    G = SHORT.copy(); G[E.G_START] = 0
    assert {e["offense"] for _, _, e in events(S, GUNS, plan(AIM_STOCK, AIM_STOCK), "allocate", G=G) if e["ship"] == 0} == {0, 3}       # 0 while the engineer is repairing


def test_escape_takes_eleven_ticks():
    S = with_(DUEL, dp=10**8); S[0, E.GOAL] = E.ESCAPE
    for gap, away in ((10, False), (11, True)):
        G = SHORT.copy(); G[E.G_START] = gap; p = plan([gap, 1, 0, 0, 0, -10, E.NEVER, 0, 1], [gap, 1, 0, 0, 0, -10, E.NEVER, 0, 1])
        assert bool(events(S, GUNS, p, "escape", G=G)) == away


def test_leaving_an_enemys_tick_draws_fire():
    S = with_(DUEL, dp=10**8); G = SHORT.copy(); G[E.G_START] = 0; p = plan([30, 1, 0, 0, 1, -10, E.NEVER, 0, 1], AIM_STOCK)
    left = {(f, r) for f, r, e in events(S, GUNS, p, "tick", G=G) if e["ship"] == 0}; passed = {(f, r) for f, r, e in events(S, GUNS, p, "overrun", G=G) if e["ship"] == 0}
    assert {x for x in left if x[1] == 1} and {x for x in left if x[1] == 1} <= passed
    fired = {}
    for f, r, e in events(S, GUNS, p, "shot", G=G): fired[f, r, e["gun"]] = fired.get((f, r, e["gun"]), 0) + 1
    assert max(fired.values()) <= 2


def test_missiles_lock_on_first_and_go_off_before_anyone_rolls():
    S = with_(DUEL, missiles=4); W = GUNS.copy(); W[[1, 3], E.W_LAUNCH] = 1; W[[1, 3], E.W_DMG] = 100; p = plan(AIM_STOCK, AIM_STOCK); p[:, :, E.P_PD] = 10**9
    locks = events(S, W, p, "lock"); fired = {(f, r, e["gun"]) for f, r, e in events(S, W, p, "launch")}
    assert fired == {(f, r, e["gun"]) for f, r, e in locks if e["margin"] >= 0} and any(e["margin"] < 0 for _, _, e in locks)
    went = 0
    for f in range(40):
        log = E.new_log(20000); _, _, n, _ = E.fight(f, S, W, p, E.DEFAULT_SETTINGS, np.zeros((2, len(E.OUT)), np.int64), log); rolled = set()
        for row in log[:n]:
            if row[1] == E.EV_PILOT: rolled.add(row[0])
            if row[1] == E.EV_MISSILE and row[6] == E.M_HIT: assert row[0] not in rolled; went += 1
    assert went > 10


def test_capacitor_grid_stores_twenty_and_feeds_one_shot_at_a_time():
    S = with_(DUEL, capacitor=1, eng=12); W = GUNS.copy(); W[:, E.W_ENERGY] = 1; p = plan(AIM_STOCK, AIM_STOCK); p[:, :, E.P_ENG] = E.E_WEAPON; held = {}
    for f in range(40):
        log = E.new_log(20000); _, _, n, _ = E.fight(f, S, W, p, SHORT, np.zeros((2, len(E.OUT)), np.int64), log); grid = [0, 0]
        for row in log[:n]:
            e = dict(zip(E.EVENTS[list(E.EVENTS)[row[1]]].split(), row[2:].tolist()))
            if row[1] == E.EV_ENGINEER: assert grid[e["ship"]] <= e["charge"] <= 20; grid[e["ship"]] = e["charge"]; held[e["charge"]] = 1
            if row[1] == E.EV_SHOT: assert e["charge"] == min(10, grid[e["ship"]]); grid[e["ship"]] -= e["charge"]
    assert 20 in held


def test_aim_costs_what_the_book_says():
    for rea, most in ((8, 1), (10, 2), (13, 3)):
        W = GUNS.copy(); W[:, E.W_REA] = rea; W[:, E.W_ROF] = 1
        assert {e["aim"] for _, _, e in events(DUEL, W, plan(AIM_STOCK, AIM_STOCK), "shot")} == {most}


# ---- round 6: System Failure, ramming, boarding and larger ships ---------------------------
def rows_of(k, x, fights=400, blow_up=0, **h):
    """What suffering a hit worth x disruption does to a ship with 1,000-damage guns, many times over, as (log, crew and guns, harm)."""
    found = []
    for f in range(fights):
        S = with_(DUEL, cargo=20, capt_lv=2, asst_lv=2); W = GUNS.copy(); G = E.DEFAULT_SETTINGS.copy(); hx = np.zeros((2, len(E.HARM)), np.int64); mfx = np.zeros((4, 5), np.int64)
        G[E.G_BLOW_UP] = blow_up; hx[0, E.A_GAMBLE] = k; state = np.zeros(2, np.int64); dis = np.zeros(2, np.int64); log = E.new_log(50); n = np.zeros(1, np.int64)
        for c, v in h.items(): (S if c.isupper() else hx)[0, getattr(E, c if c.isupper() else "A_" + c.upper())] = v
        seeded(f); again = E.suffer(0, 1, x, 1000, 1, S, W, G, dis, state, hx, mfx, np.zeros(2, np.int64), np.zeros((2, len(E.OUT)), np.int64), log, n)
        ev = [(list(E.EVENTS)[r[1]], dict(zip(E.EVENTS[list(E.EVENTS)[r[1]]].split(), r[2:].tolist()))) for r in log[:n[0]]]
        found.append((ev, S, W, hx, mfx, int(state[0]), int(dis[0]), bool(again)))
    return found


@E.njit
def seeded(k): np.random.seed(k)


def test_when_a_captain_gambles():
    assert all(r[5] == 1 and r[6] == 16 and not r[0] for r in rows_of(E.NO_GAMBLE, 16, 20))
    assert all(r[5] == 0 and r[6] == 8 for r in rows_of(E.LAST_RESORT, 8, 20)) and all(r[6] == 0 and r[0][0][0] == "failure" for r in rows_of(E.GAMBLE_EARLY, 8, 20))


def test_system_failure_table():
    for x, mod in ((8, -4), (16, -5), (20, -6), (28, -7), (56, -8)):
        for ev, S, W, hx, mfx, state, dis, again in rows_of(E.GAMBLE_EARLY, x, 300):
            e = ev[0][1]; assert e["mod"] == mod and e["number"] == e["dice"] + mod and 1 <= e["dice"] <= 10 and dis == 0
            assert (e["system"] == E.Y_BLOWN) == (e["number"] <= 0) == (state == 1)
            if e["number"] == 1: assert hx[0, E.A_ENGINE] == 30
            if e["number"] == 3: assert S[0, [E.MOVE, E.OFF, E.DEF]].tolist() == [-1, -1, -1]
            if e["number"] == 5: assert mfx[:2, E.M_DOWN].sum() == 1 and hx[0, E.A_GUNS] == 15
            if e["number"] == 6: assert 5 <= hx[0, E.A_BLUR] <= 10 and (e["hazard"] == 2 or (W[:2, E.W_GUN] == GUNS[:2, E.W_GUN] - hx[0, E.A_BLUR]).all()) and hx[0, E.A_SENSORS] == 30
            if state == 0 and e["system"] != E.Y_LIFE: assert (e["hazard"] > 0) == (e["hazard_dice"] + mod < 0); assert hx[0, E.A_FIRE] == (250 if e["hazard"] == 1 else 0)
    half = [r[5] for r in rows_of(E.LAST_RESORT, 16, 2000)]; assert abs(np.mean(half) - .5) < .04          # 1 to 5 on the d10


def test_second_and_third_engine_failure():
    for hits, left in ((1, E.GONE), (2, None)):
        for ev, S, W, hx, mfx, state, dis, again in rows_of(E.LAST_RESORT, 16, 300, engine_hits=hits, engine=1):
            if ev[0][1]["number"] == 1: assert state == 1 if left is None else hx[0, E.A_ENGINE] == left


def test_a_lost_gamble_leaves_a_wreck_unless_the_settings_blow_it_up():
    for blow in (0, 1):
        lost = [r for r in rows_of(E.LAST_RESORT, 16, 100, blow_up=blow) if r[0][0][1]["number"] <= 0]
        assert lost and all(r[5] == 1 and r[3][0, E.A_BLOWN] == blow for r in lost)
    assert not any(r[3][0, E.A_BLOWN] for r in rows_of(E.LAST_RESORT, 16, 50, blow_up=1) if r[5] == 0)


def test_crew_and_cargo_take_turns():
    kinds = lambda **k: {r[0][0][1]["system"] for r in rows_of(E.LAST_RESORT, 16, 400, **k) if r[0][0][1]["number"] == 2}
    assert kinds() == {E.Y_CREW, E.Y_CARGO} and kinds(crew=1) == {E.Y_CARGO} and kinds(cargo=1) == {E.Y_CREW} and kinds(CARGO=0) == {E.Y_CREW, E.Y_HULL}


def test_crew_wounds_lower_skills():
    seen = set()
    for ev, S, W, hx, mfx, state, dis, again in rows_of(E.LAST_RESORT, 16, 600):
        for k, e in ev[1:]:
            if e["intensity"]: assert e["loss"] == (2 if e["margin"] >= -3 else 4 if e["margin"] >= -6 else 8)
            else: assert e["loss"] == (4 if e["margin"] < 0 else 2) and e["margin"] < 3
            if e["gun"] >= 0: assert W[e["gun"], E.W_GUN] <= GUNS[e["gun"], E.W_GUN] - e["loss"]
            else: assert S[0, E.POSTS[e["post"]]] <= DUEL[0, E.POSTS[e["post"]]] - e["loss"] if e["post"] < 3 else True
            seen.add(e["loss"])
    assert seen >= {2, 4, 8}


FAIL = [0, 0, 0, 0, 1, -10, E.NEVER, 0, 1]


def fragile(**k): return with_(DUEL, cargo=20, **k)


def gambling(a=E.LAST_RESORT, b=E.LAST_RESORT, touch=0, **k):
    p = plan(FAIL, FAIL); p[0, :, E.P_GAMBLE] = a; p[1, :, E.P_GAMBLE] = b; p[:, :, E.P_TOUCH] = touch
    for c, v in k.items(): p[:, :, getattr(E, "P_" + c.upper())] = v
    return p


def stories(S, W, p, fights=60, G=E.DEFAULT_SETTINGS):
    for f in range(fights):
        log = E.new_log(20000); _, _, n, _ = E.fight(f, S, W, p, G, np.zeros((len(S), len(E.OUT)), np.int64), log)
        yield f, [(int(r[0]), list(E.EVENTS)[r[1]], dict(zip(E.EVENTS[list(E.EVENTS)[r[1]]].split(), r[2:].tolist()))) for r in log[:n]]


def test_a_dead_engine_stops_the_ship_and_its_lasers_until_it_is_restarted():
    S = fragile(); W = GUNS.copy(); W[:, E.W_ENERGY] = 1; down = restarted = 0
    for f, rows in stories(S, W, gambling(), 300):
        out = {}
        for r, k, e in rows:
            if k == "failure" and e["system"] == E.Y_ENGINE and not e["state"]: out[e["ship"]] = e["left"]; down += 1
            if k == "fix" and e["what"] == 2:
                assert e["left"] == max(0, out[e["ship"]] - max(0, e["margin"])); out[e["ship"]] = e["left"]
                if not e["left"]: del out[e["ship"]]; restarted += 1
            if k in ("shot", "tick", "dodge"): assert e["ship"] not in out, (f, r, k)
    assert down > 20


def test_fire_burns_inside_the_ship_and_is_fought_first():
    S = fragile(field=0); burned = put = 0
    W = GUNS.copy(); W[:, E.W_DMG] = 1000
    for f, rows in stories(S, W, gambling(), 300):
        fire = [0, 0]
        for (r, k, e), after in zip(rows, rows[1:] + [None]):
            if k == "failure" and e["hazard"] == 1: assert e["amount"] == 250; fire[e["ship"]] += e["amount"]
            if k == "burning": assert e["fire"] == fire[e["ship"]]; assert after[1] == "hit" and after[2]["dp_took"] == e["total"] and after[2]["armor_took"] == 0; burned += 1
            if k == "fix" and e["what"] == 1: assert e["left"] == max(0, fire[e["ship"]] - 50 * max(0, e["margin"])); fire[e["ship"]] = e["left"]; put += 1
            if k == "engineer": assert fire[e["ship"]] == 0
    assert burned > 10 and put > 10


def test_damaged_hull_costs_double_and_stops_at_four():
    S = with_(DUEL, move=-1, off=-1, pilot=30); S[:, E.DEF] = -1; G = SHORT.copy()
    first = {}
    for f, r, e in events(S, GUNS, plan([0, 1, 0, 0, 1, -10, E.NEVER, 0, 1], AIM_STOCK), "tick", G=G): first.setdefault((f, r, e["ship"]), []).append(e["cost"])
    assert first and all(c[0] == 4 and set(c[1:]) <= {2} and len(c) <= 4 for c in first.values())
    G[E.G_START] = 0; rows = [e for _, _, e in events(S, GUNS, plan(AIM_STOCK, AIM_STOCK), "allocate", G=G)]
    assert max(e["offense"] for e in rows) == 4 and min(e["defense"] for e in rows) >= -1


def test_lasting_disruption_when_ships_fight_on():
    G = E.DEFAULT_SETTINGS.copy(); G[E.G_FIGHT_ON] = 24; stuck = 0
    for f, rows in stories(DUEL, GUNS, gambling(E.NO_GAMBLE, E.NO_GAMBLE), 100, G):
        low = [0, 0]
        for r, k, e in rows:
            if k == "lasting":
                assert e["mod"] in (-5, -8, -11, -14)
                if e["stuck"]: low[e["ship"]] = 8; stuck += 1
            if k == "engineer": assert e["dis"] >= low[e["ship"]]
            if k == "hit": assert e["state"] == (e["dis"] >= 24)
    assert stuck > 10


def test_ramming_hurts_both_ships_alike():
    S = with_(DUEL, dr=0, pilot=8); G = SHORT.copy(); G[E.G_START] = 0; hit = 0
    for f, rows in stories(S, GUNS, gambling(touch=E.RAM), 60, G):
        for i, (r, k, e) in enumerate(rows):
            if k != "ram": continue
            assert e["base"] == S[e["ship"], E.DP] // 10 and e["margin"] == e["dice"] + e["bonus"] + e["eased"] + e["offense"] - 10
            if e["margin"] >= 0:
                took = [q for q in rows[i + 1:i + 9] if q[1] == "hit"][:2]; assert took[0][2]["ship"] == e["target"] and took[0][2]["damage"] == e["total"]; hit += 1
                if took[0][2]["state"] == 0 and took[1:]: assert took[1][2]["damage"] == e["total"]
    assert hit > 10


BOARDERS = dict(goal=E.BOARD, grapple=2, penetrator=1, marines=4)


def test_boarding_takes_every_step_in_order():
    S = with_(DUEL, dp=10**8); S[0, E.PILOT] = 10
    for c, v in BOARDERS.items(): S[0, E.SHIP.index(c)] = v
    G = SHORT.copy(); G[E.G_START] = 0; G[E.G_MAX] = 60; p = gambling(); p[0, :, E.P_TOUCH] = E.GRAPPLE_ON; p[0, :, E.P_POST] = E.OFFENSE; ends = {"won": 0, "lost": 0}
    for f, rows in stories(S, GUNS, p, 60, G):
        steps = [(r, k, e) for r, k, e in rows if k in ("dock", "breach", "boarders", "seize", "undock")]; stage = 0
        for r, k, e in steps:
            if k == "dock":
                assert stage == 0; assert e["rating"] == 4 and (e["grapple_bonus"], e["target_bonus"]) == (4, 2)
                assert e["held"] == (e["margin"] >= 0 and e["grapple"] + 4 > e["target_grapple"] + 2); stage = e["held"]
            elif k == "breach": assert stage == 1; stage = 2 if e["open"] else 1
            elif k == "boarders":
                assert stage == 2 and e["margin"] == e["dice"] + 6 - e["target_dice"] - 2; assert e["result"] == (1 if e["margin"] >= 3 else -1 if e["margin"] <= -3 else 0)
                stage = 3 if e["result"] == 1 else 9 if e["result"] else 2; ends["lost"] += stage == 9
            elif k == "undock": assert stage in (1, 2, 9, 3); stage = 9 if stage == 9 else 0
            elif k == "seize": assert stage == 3 and e["need"] == 13 and e["bonus"] == 2; ends["won"] += e["state"]
        locked = {(r, 0) for r, k, e in steps if k == "breach"}
        assert not any(k == "tick" and (r, 0) in locked for r, k, e in rows)
        if rows and any(k == "seize" and e["state"] for _, k, e in rows): assert E.fight(f, S, GUNS, p, G, np.zeros((2, len(E.OUT)), np.int64), E.new_log())[3] == E.BY_BOARDING
    assert ends["won"] > 10 and ends["lost"] > 3


def test_bigger_tubes_fire_bigger_missiles():
    """A tube's damage is the size of its missiles, as a percentage. Orders about big missiles go by the kind, not the size."""
    S = with_(DUEL, missiles=1, rockets=1); W = GUNS.copy(); W[1, E.W_LAUNCH] = 1; W[1, E.W_DMG] = 100; p = plan(AIM_STOCK, AIM_STOCK)
    small = [e["damage"] for _, _, e in events(S, W, p, "launch")]; X = W.copy(); X[X[:, E.W_LAUNCH] > 0, E.W_DMG] = 400
    big = events(S, X, p, "launch"); assert set(small) == {5000, 500} and {e["damage"] for _, _, e in big} == {20000, 2000}
    hits = [e for _, _, e in events(S, X, p, "damage") if e["gun"] < 0]; assert hits and all(e["base"] in (20000, 2000, 200) for e in hits)


def test_a_grappled_ship_can_break_free():
    S = with_(DUEL, dp=10**8); S[0, E.PILOT] = 10; S[1, E.NITRO] = 2; S[1, E.PILOT_REA] = 20
    for c, v in BOARDERS.items(): S[0, E.SHIP.index(c)] = v
    G = SHORT.copy(); G[E.G_START] = 0; G[E.G_MAX] = 30; p = gambling(); p[0, :, E.P_TOUCH] = E.GRAPPLE_TIGHT; p[0, :, E.P_POST] = E.OFFENSE; seen = set()
    step = lambda m: 1 if m <= 3 else 2 if m <= 6 else 3 if m <= 9 else 4
    for f, rows in stories(S, GUNS, p, 80, G):
        level = 0; nitro = 2; bridge = False
        for r, k, e in rows:
            if k == "dock" and e["held"]: level = step(e["grapple"] + e["grapple_bonus"] - e["target_grapple"] - e["target_bonus"]); bridge = False
            elif k == "boarders": bridge = e["result"] == 1
            elif k == "clamp":
                m = e["dice"] + e["bonus"] + e["burn"] + e["nitro"] - e["target_dice"] - e["target_bonus"]
                assert e["margin"] == m and e["before"] == level > 0 and not bridge
                assert (e["bonus"], e["target_bonus"]) == ((4, 2) if e["tighten"] else (2, 4)); assert e["burn"] in (0, 4) and e["nitro"] in (0, 2)
                if e["tighten"]: assert e["burn"] == e["nitro"] == 0; want = level if m < 0 else max(level, step(m)) if step(m) != level else min(4, level + 1)
                else: want = level if m < 0 else max(0, level - step(m))
                assert e["level"] == want; level = want; seen |= {("tighten" if e["tighten"] else "again" if e["again"] else "break", m >= 0), ("burn", e["burn"] > 0), ("nitro", e["nitro"] > 0), ("free", level == 0)}
            elif k == "undock": level = 0
    assert seen == {(k, v) for k in ("tighten", "again", "break", "burn", "nitro", "free") for v in (True, False)}
    G[E.G_BREAK] = 0; assert not events(S, GUNS, p, "clamp", G=G)


def test_a_gun_can_open_the_hull():
    S = with_(DUEL, dp=10**8); S[0, E.GOAL] = E.BOARD; S[0, E.PILOT] = 10; G = SHORT.copy(); G[E.G_START] = 0; G[E.G_MAX] = 40; p = gambling(); p[0, :, E.P_TOUCH] = E.GRAPPLE_ON
    found = [e for _, _, e in events(S, GUNS, p, "breach", G=G)]; assert found and all(e["gun"] in (0, 1) and e["total"] >= 100 for e in found)
    none = with_(S, field=10**8); assert not events(none, GUNS, p, "breach", G=G)              # a power field stops the gun, though not the grapple
    assert events(none, GUNS, p, "dock", G=G)


def test_a_ship_out_to_board_does_not_blow_up_its_prize():
    S = fragile(); S[0, E.GOAL] = E.BOARD; G = E.DEFAULT_SETTINGS.copy(); G[E.G_BLOW_UP] = 1; out = E.simulate(3000, 1, S, GUNS, gambling()[None], G)[2]
    assert out[1, E.O_BLOWN] == 0 and out[0, E.O_BLOWN] > 100


def test_stations_hold_their_place_and_draw_every_battery():
    S = with_(DUEL, dp=10**8); S[1, [E.STATION, E.LEASH]] = 1, 2; W = GUNS.copy(); W[1, E.W_BAT] = 1
    ticks = [e for _, _, e in events(S, W, plan([10, 0, 0, 0, 0, -10, E.NEVER, 0, 1], [0, 0, 0, 0, 1, -10, E.NEVER, 0, 1]), "tick", G=SHORT) if e["ship"] == 1]
    assert ticks and min(e["end"] for e in ticks) == 8 and {e["cost"] for e in ticks} == {2}
    G = SHORT.copy(); G[E.G_START] = 0
    fired = lambda kind, bat: {e["gun"] for _, _, e in events(with_(S, station=[0, kind]), with_gun(W, bat), plan(AIM_STOCK, AIM_STOCK), "shot", G=G) if e["ship"] == 0}
    assert fired(0, 1) == {0} and fired(1, 1) == {0, 1} and fired(1, 3) == {0} and fired(2, 3) == {0, 1}


def with_gun(W, battery):
    W = W.copy(); W[1, E.W_BAT] = battery; return W


def test_exposed_component():
    S = with_(DUEL, dp=10**6); S[1, [E.EXPOSE, E.EXP_DP, E.EXP_DR, E.EXP_PEN]] = E.Y_ENGINE, 600, 20, 50
    p = plan(AIM_STOCK, AIM_STOCK); p[0, :, E.P_PART] = E.AT_PART; out = 0
    for f, rows in stories(S, GUNS, p, 60, SHORT):
        lost = 0; dead = False
        for r, k, e in rows:
            if k == "shot" and e["ship"] == 0: assert e["called"] == (0 if dead else -6)
            if k == "shot" and e["ship"] == 1: assert e["called"] == 0
            if k == "part_hit":
                assert not dead; lost += e["took"]; assert e["lost"] == lost and e["took"] == max(0, e["damage"] - 20)
                assert e["out"] == (lost >= 1200 or (e["took"] > 0 and lost >= 200 and e["dice"] + 2 + (-2 if lost >= 600 else 0) < 10)); dead = bool(e["out"]); out += dead
            if k == "tick" and e["ship"] == 1: assert not dead
    assert out > 10


def test_the_new_rules_leave_a_mirror_match_even():
    S = DUEL[[0, 0]].copy(); S[1, E.SIDE] = 1; S[1, E.GROUP] = 1; W = GUNS.copy(); W[2:, E.W_GUN:] = W[:2, E.W_GUN:]
    w = E.simulate(40000, 3, S, W, gambling(E.LAST_RESORT, E.LAST_RESORT, E.RAM)[None], E.DEFAULT_SETTINGS)[0]
    assert abs(w[1] - w[2]) / 40000 < 0.015


def test_story_agrees_with_the_engine_on_round_six():
    import story
    S = fragile(goal=E.BOARD, grapple=4, penetrator=1, marines=2, expose=E.Y_GUNS, exp_dp=600); G = E.DEFAULT_SETTINGS.copy(); G[E.G_START] = 2; seen = set()
    for f in range(80):
        t = story.Story(S, GUNS, G, ["A", "B"], ["gun"] * 4).tell(f, gambling(touch=1 + f % 2, part=f // 2 % 2)); assert t["problems"] == []; seen |= {s["k"] for s in t["steps"]}
    assert seen >= {"failure", "ram", "dock", "clamp", "breach", "boarders", "seize", "part_hit", "fix", "wounded"}


def test_a_captain_can_copy_the_enemys_plan():
    m = T.Match(DUEL, GUNS, None, {0: {E.P_ENG: E.E_NONE}}, 1); p = m.start_plan(); p[1, :, E.P_RANGE] = 3; p[1, :, E.P_ENG] = E.E_BOOST; q = m.borrow(0, p)
    assert (q[0, :, E.P_RANGE] == 3).all() and (q[0, :, E.P_ENG] == E.E_NONE).all()      # but not an order the user has ruled out
    assert (q[1] == p[1]).all()
