"""Checks the engine against numbers printed in the rulebooks. Run: python -m pytest tests"""
import os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import engine as E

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
    return E.to_hit(w, i, t, DUEL, GUNS, E.DEFAULT_SETTINGS, np.array([0, ticks]), z, np.array([off, 0]), z, z, ew, np.zeros(8, np.int64))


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
    S = with_(DUEL, nitro=2, missiles=1, rockets=1); W = GUNS.copy(); W[1, E.W_LAUNCH] = 1; p = plan(AIM_STOCK, AIM_STOCK)
    out = E.simulate(60, 0, S, W, p[None], E.DEFAULT_SETTINGS)[2].sum(0)
    fired = [e["damage"] for _, _, e in events(S, W, p, "launch")]
    assert out[E.O_NITRO] == len(events(S, W, p, "nitro")) > 0 and out[E.O_LAUNCH] == len(fired) and out[E.O_ROCKET] == fired.count(500) > 0


def test_fuel_burns():
    S = with_(DUEL, dp=10**8)                          # nobody can be hurt, so it goes to the round limit
    G = E.DEFAULT_SETTINGS.copy(); G[E.G_MAX] = 25
    out = E.simulate(16, 3, S, GUNS, plan(AIM_STOCK, AIM_STOCK)[None], G)[2]
    assert (out[:, E.O_FUEL] == 32).all()              # rounds 11 and 21, as Space Combat p. 9 says
    burn = [0, 0, 0, 0, E.E_BURN, -10, E.NEVER, 0, 1]; S = with_(S, eng=20)
    out = E.simulate(16, 3, S, GUNS, plan(burn, AIM_STOCK)[None], G)[2]
    assert out[0, E.O_FUEL] == 16 * (2 + 7) and out[1, E.O_FUEL] == 32         # and a Hard Burn every 4 rounds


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


def test_assistant_repairs_by_level_or_adds_level():
    S = with_(DUEL, asst=4, asst_lv=2, flywheel=1); fly = [0, 0, 0, 0, E.E_FLY, -10, E.NEVER, 0, 1]
    rows = [e for _, _, e in events(S, GUNS, plan(fly, fly), "assistant")]
    assert all(e["repaired"] <= 2 and (e["margin"] >= 0 or e["repaired"] == 0) for e in rows)
    assert any(e["repaired"] == 2 for e in rows)
    assert any(e["assist"] == 2 for _, _, e in events(S, GUNS, plan(fly, fly), "engineer"))


def test_captain_lends_points_to_one_roll():
    for helps, event in ((E.TO_PILOT, "pilot"), (E.TO_ENGINEER, "engineer"), (E.TO_GUNNER, "shot")):
        S = with_(DUEL, capt=4, capt_lv=2); p = plan(AIM_STOCK, AIM_STOCK); p[:, :, E.P_CAPT] = helps
        lent = {(f, r, e["ship"]): max(0, e["margin"]) for f, r, e in events(S, GUNS, p, "captain")}
        got = {}
        for f, r, e in events(S, GUNS, p, event):
            if e["lent"]: assert (f, r, e["ship"]) not in got and e["lent"] == lent[f, r, e["ship"]]; got[f, r, e["ship"]] = 1
        assert got


def test_one_shot_gun_fires_once():
    W = GUNS.copy(); W[:, E.W_AMMO] = 1
    per = {}
    for f, r, e in events(DUEL, W, plan(AIM_STOCK, AIM_STOCK), "shot"): per[f, e["gun"]] = per.get((f, e["gun"]), 0) + 1
    assert set(per.values()) == {1}


def test_flywheel_doubles():
    # Components p. 5: 10 points to fill, then level + 2, doubling after 15 more points and 20 after that
    assert [E.flywheel_gives(n, 2) for n in (0, 9, 10, 24, 25, 44, 45, 70)] == [0, 0, 4, 4, 8, 8, 16, 32]


def test_missile_orders_and_flares():
    S = with_(DUEL, missiles=2, rockets=2, flares=1); W = GUNS.copy(); W[[1, 3], E.W_LAUNCH] = 1
    hold = plan(AIM_STOCK, AIM_STOCK); hold[:, :, E.P_LAUNCH] = E.HOLD
    assert not events(S, W, hold, "launch")
    small = plan(AIM_STOCK, AIM_STOCK); small[:, :, E.P_LAUNCH] = E.ROCKETS_FIRST
    first = {}
    for f, r, e in events(S, W, small, "launch"): first.setdefault((f, e["ship"]), e["damage"])
    assert set(first.values()) == {500}
    flares = [e for _, _, e in events(S, W, plan(AIM_STOCK, AIM_STOCK), "flare")]
    assert flares and all(e["margin"] == e["dice"] + e["bonus"] + 8 + e["eased"] - 10 and e["need"] == 4 for e in flares)


def test_missile_that_runs_dry_blasts_its_target():
    S = with_(DUEL, missiles=4); W = GUNS.copy(); W[1, E.W_LAUNCH] = 1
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
    for rea, most in ((4, 0), (5, 1), (10, 2), (15, 3), (20, 4)):
        rows = [e for _, _, e in events(with_(S, sens_rea=rea), GUNS, watching(15), "sensors")]
        assert max(bin(e["jobs"]).count("1") for e in rows) == most
    assert all(e["jobs"] == E.J_JAM for _, _, e in events(S, GUNS, watching(E.J_JAM), "sensors"))


def test_a_lone_pilot_gives_up_shots_for_sensor_work():
    S = with_(DUEL, solo=1, pilot_rea=15, eng_lv=0, ecm=1); spent = {}
    for name in ("shot", "dodge"):
        for f, r, e in events(S, GUNS, watching(E.J_ECM), name): spent[f, r, e["ship"]] = spent.get((f, r, e["ship"]), 0) + (2 if e.get("aim") else 1)
    assert max(spent.values()) == 1


def test_ecm_and_suite_only_work_when_run():
    S = with_(DUEL, ecm=2, suite=1); far = [2] + AIM_STOCK[1:]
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


def test_decoy_draws_half_the_shots_until_hit():
    S = with_(DUEL, dp=10**8); S[0, E.DECOYS] = 99; S[0, E.SENS] = 20; G = E.DEFAULT_SETTINGS.copy(); G[E.G_MAX] = 20      # nobody is hurt, and the decoys always work
    p = watching(E.J_DECOY); shots = [e for _, _, e in events(S, GUNS, p, "shot", G=G) if e["target"] == 0]; fooled = [e for _, _, e in events(S, GUNS, p, "decoyed", G=G)]
    assert {e["ship"] for e in fooled} == {0} and any(e["gone"] for e in fooled) and any(not e["gone"] for e in fooled)
    assert .2 < len(fooled) / len(shots) < .5                       # less than half, as a hit leaves the ship bare until the next round
    out = E.simulate(60, 0, S, GUNS, p[None], G)[2]; launched = [e for _, _, e in events(S, GUNS, p, "sensors", G=G) if e["jobs"] & E.J_DECOY]
    assert out[0, E.O_DECOY] == len(launched) > 60


def test_stealth_hull_needs_a_lock():
    S = DUEL.copy(); S[0, E.STEALTH] = 1; S[:, E.MISSILES] = 2; W = GUNS.copy(); W[3, E.W_LAUNCH] = 1; far = [2] + AIM_STOCK[1:]; p = plan(far, far)
    sensed = {(f, r, e["ship"]): e["margin"] for f, r, e in events(S, W, p, "sensors")}; seen = set()
    for f, r, e in events(S, W, p, "shot"):
        hidden = e["target"] == 0 and e["km"] >= 1000 and sensed[f, r, e["ship"]] < 4
        assert e["hide"] == (-3 if hidden else 0); seen.add(hidden)
    assert seen == {True, False}
    assert all(sensed[f, r, 1] >= 4 for f, r, e in events(S, W, p, "launch") if e["distance"] > 0)
    assert any(e["reason"] == E.H_LOCK for _, _, e in events(S, W, p, "hold"))
    burn = [2, 0, 0, 0, E.E_BURN] + AIM_STOCK[5:]; S[0, E.ENG] = 30                # a ship that is always burning is always seen
    assert all(e["hide"] == 0 for _, _, e in events(S, GUNS, plan(burn, far), "shot"))


def test_ecm_can_blind_a_missile():
    S = with_(DUEL, missiles=4); S[0, E.ECM] = 1; W = GUNS.copy(); W[3, E.W_LAUNCH] = 1; p = watching(0); p[:, :, E.P_PD] = 10**9
    tries = events(S, W, p, "softkill"); per = {}
    assert tries and all(e["ship"] == 0 and e["need"] == 4 and e["margin"] == e["dice"] + e["bonus"] - 4 - e["dis"] - 10 for _, _, e in tries)
    for f, r, e in tries: per[f, r] = per.get((f, r), 0) + 1
    assert max(per.values()) <= 2
    out = E.simulate(60, 0, S, W, p[None], E.DEFAULT_SETTINGS)[2]; assert out[0, E.O_SOFT] == sum(e["margin"] >= 4 for _, _, e in tries)
    p[:, :, E.P_SENSE] = E.J_ECM; per = {}
    for f, r, e in events(S, W, p, "softkill"): per[f, r] = per.get((f, r), 0) + 1
    assert max(per.values()) == 1                                    # running ECM against guns uses half the operator's REA
