"""Checks the engine against numbers printed in the rulebooks. Run: python -m pytest tests"""
import os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import engine as E

DUEL = np.array([  # The Last Minute and the Proxima Raider, Space Combat p. 3
    [0, 0, 5333, 0, 0, 30, 72, 3, 3, 3, 4, 2, 11, 4, 2, 4, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    [1, 1, 2667, 0, 0, 30, 72, 4, 4, 4, 4, 2, 10, 4, 2, 4, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0]], np.int64)
GUNS = np.array([[i, 250, 1, 2, 250, 0, 0, 0, 0, 0] + [[2, 10, 4, 3], [2, 10, 3, 2]][i] for i in (0, 0, 1, 1)], np.int64)


def plan(a, b):
    p = np.zeros((2, E.SITUATIONS, len(E.PLAN)), np.int64); p[0, :] = a; p[1, :] = b
    return p


def hit(w, i, t, ticks, off=0):
    z = np.zeros(2, np.int64)
    return E.to_hit(w, i, t, DUEL, GUNS, np.array([0, ticks]), z, np.array([off, 0]), z, z, z, z, np.zeros(8, np.int64))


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
