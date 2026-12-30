"""Checks the rules and numbers of the rebalance: converging courses, hardpoint sizes, missile packs, torpedoes, point defense and missile screens."""
import os, sys
import numpy as np
import openpyxl
import pytest
HERE = os.path.join(os.path.dirname(__file__), ".."); sys.path.insert(0, HERE)
import engine as E, sheets, story, tactics as T

SHEET = os.path.join(HERE, "Ships and Battle Setup.xlsx"); BOOK = sheets.Book(SHEET)
DRAFT = BOOK.settings()
QUITTERS = DRAFT.copy(); QUITTERS[E.G_GIVE_UP] = 3      # the draft with fleets of three or more giving up
G = E.DEFAULT_SETTINGS.copy(); G[[E.G_LINE, E.G_TRACK]] = 3      # converging courses are off in the draft, and on for these tests
LOADS = {"guns": ("Autocannon", "Autocannon"), "beams": ("Laser", "Ion caster"), "brawl": ("Rail gun", "Plasma maul"), "missile": ("Missile Pack", "Autocannon"), "torpedo": ("Torpedo Tube", "Autocannon")}


def fitted(name):
    """A stock ship and what to change on it, from a name such as "Pinnace, missile": its guns by turns of the load's two weapons, and some point defense."""
    hull, load = name.split(", "); ship = f"Stock {hull}"; s = BOOK.ships[ship]; change = {}; guns = {}
    for k, w in enumerate(BOOK.gun_names(ship)): w = f"{LOADS[load][k % 2]} {w[-1]}"; guns[w] = guns.get(w, 0) + 1
    guns["Point Defense Turret"] = max(1, sheets.num(BOOK.hulls[hull]["Point defense turrets"]) // 2)
    for k in sheets.SLOTS:
        x = "" if k == 1 else f"#{k}"; w, q = list(guns.items())[k - 1] if k <= len(guns) else (None, None)
        change.update({f"Weapon {k}": w, "Qty" + x: q, "Battery" + x: 0})
    return ship, change


def fleet(a, b, goals=(E.CRIPPLE, E.CRIPPLE), change=({}, {})):
    """Arrays for two sides, each a list of ships on the Ships tab."""
    S, W, names, guns = [], [], [], []
    for side, ships in enumerate((a, b)):
        for n in ships:
            ship, fit = fitted(n); fit.update(change[side]); row, g = BOOK.ship(ship, "Everyday crew", side, side, goals[side], len(S), fit)
            S.append(row); W += g; names.append(f"{n} {len(S)}"); guns += BOOK.gun_names(ship, {**BOOK.ships[ship], **fit})
    return np.array(S, np.int64), np.array(W, np.int64), names, guns


def told(a, b, seeds=6, settings=G, **k):
    """The steps of a few fights, after checking that the log adds up to what the engine did."""
    S, W, names, guns = fleet(a, b, **k); s = story.Story(S, W, settings, names, guns); p = T.Match(S, W, settings).start_plan()
    fights = [s.tell(seed, p) for seed in range(seeds)]
    for f in fights: assert not f["problems"], f["problems"][:3]
    return fights


def events(S, W, plan, settings, seed, kind):
    log = E.new_log(60000); E.fight(seed, S, W, plan, settings, np.zeros((len(S), len(E.OUT)), np.int64), log); names = list(E.EVENTS)
    return [dict(zip(E.EVENTS[kind].split(), (int(x) for x in r[2:])), round=int(r[0])) for r in log if r[0] and names[r[1]] == kind]


def duel(a="Pinnace, guns", b="Pinnace, guns", **k):
    S, W, _, _ = fleet([a], [b], **k); return S, W, T.Match(S, W, G).start_plan()


def test_the_line_shrinks_to_two_spaces():
    S, W, p = duel(); p[:, :, E.P_RANGE] = 13; seen = {}      # both hang back, so the fight lasts
    for seed in range(20):
        for e in events(S, W, p, G, seed, "converge"): seen[e["round"]] = (e["low"], e["high"], e["bonus"])
    for r, (low, high, bonus) in seen.items():
        assert high - low + 1 == max(2, 13 - r) and bonus == min(12, r - 2) and 0 <= low <= high <= 10
    assert min(seen) == 3 and max(seen) >= 8
    lows = [seen[r][0] for r in sorted(seen)][:8]; assert lows == [1, 1, 2, 2, 3, 3, 4, 4]      # alternate ends


def test_no_ship_stays_past_the_ends():
    S, W, p = duel(); p[:, :, E.P_RANGE] = 13
    for seed in range(20):
        ends = {e["round"]: e for e in events(S, W, p, G, seed, "converge")}
        for t in events(S, W, p, G, seed, "tick"):
            if t["round"] in ends: assert ends[t["round"]]["low"] <= t["end"] <= ends[t["round"]]["high"]


def test_a_ship_getting_away_opens_the_line():
    S, W, p = duel(goals=(E.CRIPPLE, E.ESCAPE)); p[1, :, E.P_RANGE] = 30
    assert all(e["low"] == -1 for e in events(S, W, p, G, 3, "converge"))
    assert E.simulate(2000, 1, S, W, p[None], G)[0][4] > 0      # some do get away


def test_the_rules_are_off_unless_asked_for():
    assert E.DEFAULT_SETTINGS[E.G_LINE] == 0 and E.DEFAULT_SETTINGS[E.G_TRACK] == 0
    S, W, p = duel(); assert not events(S, W, p, E.DEFAULT_SETTINGS, 1, "converge")


def test_a_pack_fires_four_at_once_three_times():
    S, W, p = duel("Pinnace, missile"); w = int(np.flatnonzero(W[:, E.W_SALVO])[0]); p[:, :, E.P_RANGE] = 5; most = 0
    for seed in range(20):
        rounds = [e["round"] for e in events(S, W, p, G, seed, "launch") if e["gun"] == w]
        assert all(rounds.count(r) == 4 for r in set(rounds)) and len(set(rounds)) <= 3; most = max(most, len(set(rounds)))
    assert most == 3


def test_a_torpedo_tube_recharges_and_carries_two():
    S, W, p = duel("Pinnace, torpedo"); w = int(np.flatnonzero(W[:, E.W_HEAVY])[0]); p[:, :, E.P_RANGE] = 3
    for seed in range(20):
        rounds = [e["round"] for e in events(S, W, p, G, seed, "launch") if e["gun"] == w]
        assert len(rounds) <= 2 and (len(rounds) < 2 or rounds[1] - rounds[0] >= 2)


def test_no_missile_is_lost_for_want_of_room():
    S, W, _, _ = fleet(["Galleon, missile"] * 5, ["Cruiser, missile"] * 2); p = T.Match(S, W, G).start_plan()
    fired = events(S, W, p, G, 1, "launch"); assert len(fired) > 192
    out = np.zeros((len(S), len(E.OUT)), np.int64); E.fight(1, S, W, p, G, out, E.new_log()); assert out[:, E.O_LAUNCH].sum() == len(fired)


def test_point_defense_shoots_only_at_missiles():
    S, W, p = duel("Pinnace, missile", "Pinnace, guns"); turrets = set(np.flatnonzero(W[:, E.W_PD]).tolist()); tries = 0
    W[:, E.W_REA] = 10                          # 3 REA a shot, so 10 is enough for three
    for seed in range(20):
        assert not turrets & {e["gun"] for e in events(S, W, p, G, seed, "shot")}
        at = [(e["round"], e["gun"]) for e in events(S, W, p, G, seed, "intercept") if e["gun"] in turrets]; tries = max([tries] + [at.count(x) for x in at])
    assert tries == 3


def test_point_defense_draws_no_dodges():
    # a gun that only shoots at missiles must not change a fight without any
    S, W, p = duel(); few = W[W[:, E.W_PD] == 0]; a = E.simulate(20000, 1, S, W, p[None], G)[0]; b = E.simulate(20000, 1, S, few, p[None], G)[0]
    assert abs(a[1] - b[1]) < 500


def test_a_screen_takes_one_shot_at_each_missile_up_to_its_limit():
    S, W, _, _ = fleet(["Clipper, missile"] * 5, ["Galleon, guns"], change=({}, {"Missile Screen": 16})); p = T.Match(S, W, G).start_plan(); tried = stopped = 0
    for seed in range(5):
        by = {}
        for e in events(S, W, p, G, seed, "screen"):
            by[e["round"]] = by.get(e["round"], 0) + 1; tried += 1; stopped += e["margin"] >= 0
            assert e["ship"] == 5 and e["margin"] == e["dice"] + 4 - 6 - 10
        assert max(by.values()) <= 16
    chance = np.mean(E.DICE + 4 - 6 >= 10); assert abs(stopped / tried - chance) < .08


def test_an_ion_caster_takes_twice_what_the_field_absorbs():
    S, W, p = duel("Pinnace, beams", change=({}, {"Power Field": 1200})); found = 0
    for seed in range(20):
        hits = events(S, W, p, G, seed, "hit")
        for e in events(S, W, p, G, seed, "stripped"):
            assert W[e["gun"], E.W_STRIP] == 100 and any(h["round"] == e["round"] and (h["field_took"] == e["lost"] or e["left"] == 0) for h in hits); found += 1
    assert found


def test_engine_upgrades_give_free_maneuver_points():
    S, W, p = duel("Drekar, guns"); fast = {e["ship"]: e["move_sp"] for e in events(S, W, p, G, 1, "pilot") if e["round"] == 1}
    S[0, E.THRUST] = 0; slow = {e["ship"]: e["move_sp"] for e in events(S, W, p, G, 1, "pilot") if e["round"] == 1}
    assert fast[0] - slow[0] == 1 and fast[1] == slow[1]


@pytest.mark.parametrize("a, b", [(["Drekar, guns"] * 2, ["Pinnace, beams"]), (["Pinnace, missile"], ["Pinnace, torpedo"]), (["Clipper, torpedo"] * 2, ["Galleon, missile"]), (["Schooner, brawl"], ["Clipper, beams"])])
def test_the_combat_log_adds_up(a, b):
    kinds = {s["k"] for f in told(a, b, change=({"Power Field": 800}, {"Missile Screen": 16, "Power Field": 800})) for s in f["steps"]}
    assert "converge" in kinds


def test_the_log_adds_up_whatever_the_orders():
    S, W, names, guns = fleet(["Pinnace, torpedo", "Drekar, beams"], ["Schooner, missile"], change=({"Power Field": 400, "Sensor Suite": "Yes"}, {"Missile Screen": 4, "Power Field": 800, "ECM level": 2}))
    m = T.Match(S, W, G); rng = np.random.default_rng(1); teller = story.Story(S, W, G, names, guns)
    for f in range(60):
        p = m.start_plan()
        for g in range(m.n_groups):
            for order, values in m.opts[g].items(): p[g, :, order] = rng.choice(values, E.SITUATIONS)
        t = teller.tell(f, p); assert not t["problems"], t["problems"][:2]


def test_hardpoint_sizes():
    size = lambda **k: sheets.Book.hardpoints({"Class": "Sloop", "Hardpoint sizes": "1C, 2B"}, **k)
    assert size() == {1: 1, 0: 2} and size(extra=2) == {1: 3, 0: 2} and sheets.Book.hardpoints({}) == {}
    with pytest.raises(SystemExit): sheets.Book.hardpoints({"Hardpoint sizes": "2 big"})
    assert BOOK.size({"Class": "Light craft"}) == -1 and BOOK.size({}) == 0


def test_what_fits():
    def wrong(**k): return BOOK.problems("Stock Pinnace", {**BOOK.ships["Stock Pinnace"], **{c.replace("_", " "): v for c, v in k.items()}})
    assert any("above its class" in x for x in wrong(Weapon_1="Autocannon C", Qty=1))      # joining stops at the hull's own class
    joined = {f"Weapon {k}": None for k in range(1, 9)}; joined.update({"Weapon 1": "Autocannon C", "Qty": 2})
    assert not BOOK.problems("Stock Schooner", {**BOOK.ships["Stock Schooner"], **joined})      # one C of its own, and two B joined
    assert wrong(Weapon_1="Autocannon A", Qty=3) and not wrong(Weapon_1="Autocannon A", Qty=2)      # one weapon to a hardpoint, of its size or smaller
    assert any("above its class" in x for x in wrong(Weapon_1="Autocannon A (split)", Qty=3))      # splitting goes two sizes down, and there is no such gun
    assert not wrong(**{"Weapon 2": "Knife Laser B", "Qty#2": 1})               # it takes no hardpoint
    assert any("limited to one" in x for x in wrong(**{"Weapon 2": "Systems Virus B", "Qty#2": 2}))
    assert any("point defense" in x for x in wrong(**{"Weapon 2": "Point Defense Turret", "Qty#2": 3}))


def test_there_is_a_stock_ship_for_every_hull():
    assert set(BOOK.ships) - {"Armored Pinnace", "Laser Pinnace"} == {f"Stock {h}" for h in BOOK.hulls}
    for n, s in ((f"Stock {h}", BOOK.ships[f"Stock {h}"]) for h in BOOK.hulls):
        hull = BOOK.hulls[s["Hull"]]; guns = BOOK.gun_names(n); sizes = BOOK.hardpoints(hull)
        assert not BOOK.problems(n) and len(guns) == sum(sizes.values()) == hull["Hardpoints"]      # a gun of its own size in every hardpoint
        assert all(w.startswith("Autocannon") and sizes[BOOK.size(BOOK.weapons[w])] == guns.count(w) for w in guns)
        cost = sum(sheets.num(s[f"Qty{x}"]) * sheets.num(BOOK.weapons[s[f"Weapon {k}"]]["Price"]) * (.5 if s[f"Battery{x}"] > 1 else 1) for k in sheets.SLOTS if s[f"Weapon {k}"] for x in ["" if k == 1 else f"#{k}"])
        assert sheets.num(s["Total price"]) == sheets.num(hull["Price"]) + cost      # guns outside battery 1 are half price


def test_hull_hardening_changes_with_every_hull():
    wb = openpyxl.load_workbook(SHEET); rows = [r for r in wb["Upgrades"].iter_rows(min_row=2, values_only=True) if r[2] == "Hull hardening"]
    assert {(r[3], r[8]) for r in rows} == {(1, .12), (2, .25), (3, .39), (1, .16), (2, .34), (3, .53)} and len(rows) == 21 and not any(r[4] for r in rows)      # a share of the hull's price, and no price for a class
    head = [c.value for c in wb["Ships"][2]]; price, hull = head.index("Upgrades $"), openpyxl.utils.get_column_letter(head.index("Hull $") + 1)
    for r in range(3, 3 + len(BOOK.ships)): assert f"ROUND(${hull}{r}*IFERROR(INDEX(Upgrades!$I$2:$I$400" in wb["Ships"][r][price].value.replace(" ", "")


def test_the_draft_sets_the_pace():
    assert DRAFT[[E.G_START, E.G_FIGHT_ON, E.G_GIVE_UP, E.G_LINE]].tolist() == [6, 16, 0, 0]
    assert E.DEFAULT_SETTINGS[[E.G_START, E.G_FIGHT_ON, E.G_GIVE_UP]].tolist() == [10, 0, 0]


def ending(S, W, p, settings, seed):
    """Ships that can still fight on each side when a fight is over, then its result and how it ended."""
    log = E.new_log(100000); r, rounds, n, how = E.fight(seed, S, W, p, settings, np.zeros((len(S), len(E.OUT)), np.int64), log); names = list(E.EVENTS)
    last = [x for x in log[:n] if names[x[1]] == "state"][-len(S):]; state = np.array([x[8] for x in last])
    return [int((state[S[:, E.SIDE] == k] == 0).sum()) for k in (0, 1)], r, how, [names[x[1]] for x in log[:n]].count("gaveup")


def test_a_fleet_gives_up_with_over_half_its_ships_out():
    S, W, _, _ = fleet(["Drekar, guns"] * 4, ["Clipper, guns"]); p = T.Match(S, W, QUITTERS).start_plan(); gave = 0
    for seed in range(200):
        left, r, how, told_so = ending(S, W, p, QUITTERS, seed); assert told_so == (how == E.BY_GIVING_UP)
        if told_so: gave += 1; assert r == 2 and left == [1, 1]
        else: assert left[0] != 1 or r == 1      # the last one may still win in the same round
    assert gave > 5
    wins = E.simulate(4000, 1, S, W, p[None], QUITTERS)[0]; assert 0 < wins[E.BY_GIVING_UP] <= wins[2] and wins[:4].sum() == 4000


def test_pairs_runners_and_the_usual_rules_never_give_up():
    for ships, goal, settings in ((["Drekar, guns"] * 2, E.CRIPPLE, QUITTERS), (["Drekar, guns"] * 4, E.ESCAPE, QUITTERS), (["Drekar, guns"] * 4, E.CRIPPLE, E.DEFAULT_SETTINGS)):
        S, W, _, _ = fleet(ships, ["Schooner, guns"], goals=(goal, E.CRIPPLE)); p = T.Match(S, W, settings).start_plan()
        assert E.simulate(2000, 1, S, W, p[None], settings)[0][E.BY_GIVING_UP] == 0


def test_disruption_adds_up_to_a_knockout():
    S, W, p = duel(); several = 0
    for seed in range(60):
        for h in events(S, W, p, DRAFT, seed, "hit"):
            if not h["gambled"]: assert (h["state"] == 1) == (h["dis"] >= 16); several += h["state"] == 1 and h["disruption"] < 16
    assert several


@pytest.mark.parametrize("a, b", [(["Drekar, guns"] * 4, ["Clipper, beams"]), (["Clipper, torpedo"] * 4, ["Galleon, missile"]), (["Drekar, brawl"] * 5, ["Pinnace, guns"] * 3)])
def test_the_log_adds_up_at_the_draft_pace(a, b):
    kinds = [s["k"] for f in told(a, b, seeds=25, settings=QUITTERS) for s in f["steps"]]; assert "gaveup" in kinds


def test_a_tube_fires_missiles_and_parasites_of_its_own_size():
    G = BOOK.settings(); assert G[E.G_MDMG] == BOOK.weapons["Missile B"]["Damage"] and G[E.G_RDMG] == BOOK.weapons["Rocket B"]["Damage"]
    for z, ship in (("A", "Stock Drekar"), ("B", "Stock Pinnace"), ("D", "Stock Clipper"), ("G", "Stock Behemoth")):
        row, guns = BOOK.ship(ship, "Everyday crew", 0, 0, E.CRIPPLE, 0, {"Weapon 1": f"Siege Tube {z}", "Qty": 1})
        assert abs(guns[0][E.W_DMG] * G[E.G_MDMG] / 100 / BOOK.weapons[f"Missile {z}"]["Damage"] - 1) < .01 and guns[0][E.W_INT] == BOOK.weapons[f"Parasite {z}"]["Intensity"]


def test_a_spinal_rail_cannon_takes_two_hardpoints_and_a_capacitor():
    s = dict(BOOK.ships["Stock Pinnace"], **{"Weapon 1": "Spinal Rail Cannon B", "Qty": 1, "Capacitor": "Yes"}); assert not BOOK.problems("x", s)
    assert BOOK.problems("x", dict(s, Capacitor="No")) and BOOK.problems("x", dict(s, **{"Weapon 2": "Autocannon B", "Qty#2": 1, "Battery#2": 0}))


def test_armor_grows_more_slowly_than_the_ship():
    main = ["Drekar", "Pinnace", "Schooner", "Clipper", "Galleon", "Cruiser", "Behemoth"]; hulls = [BOOK.hulls[h] for h in main]
    value = {(r[1], r[3]): r[5] for r in openpyxl.load_workbook(SHEET, data_only=True)["Upgrades"].iter_rows(min_row=2, values_only=True) if r[2] == "Armor"}
    for small, big in zip(hulls, hulls[1:]):
        for armor in (lambda h: h["Standard DR"], lambda h: value[h["Class"], 1], lambda h: value[h["Class"], 2]):
            assert 1 < armor(big) / armor(small) < min(big["DP"] / small["DP"], big["Tons"] / small["Tons"])


def test_every_class_has_the_extra_gear():
    ups = [r for r in openpyxl.load_workbook(SHEET, data_only=True)["Upgrades"].iter_rows(min_row=2, values_only=True) if r[0]]
    for gear in ("Flywheel", "Capacitor", "Nitro charge", "Stealth Hull", "Shield Recharge", "Flare Canister", "Flare", "Decoy", "Jammer", "Computer Firewall", "Anti-Grapple", "EMP Shielding", "Boarding Penetrator", "Marine", "Missile", "Rocket", "Parasite"):
        costs = [r[4] for r in ups if r[2] == gear]; assert len(costs) == 7 and costs == sorted(costs) and costs[0] > 0
    for w in ("Targeting Virus", "Systems Virus", "Tractor Beam", "Harpoon", "EMP Cannon, weapons", "EMP Cannon, sensors", "Heavy EMP Cannon", "Knife Laser", "Laser Lance", "Spinal Rail Cannon", "Siege Tube", "Rocket Tube", "Missile", "Rocket", "Parasite"):
        rows = [BOOK.weapons[f"{w} {z}"] for z in "ABCDEFG"]; assert [BOOK.size(r) for r in rows] == list(range(-1, 6)) and all(a["Price"] < b["Price"] for a, b in zip(rows, rows[1:]))
    ws = openpyxl.load_workbook(SHEET)["Ships"]; head = [c.value for c in ws[2]]; f = ws.cell(3, head.index("Upgrades $") + 1).value
    for c in head[head.index("Notes") + 1:]: assert c == "Other cost" or f"{openpyxl.utils.get_column_letter(head.index(c) + 1)}3" in f, c      # each column is in the price


def test_filling_hardpoints():
    left = sheets.Book.unmounted
    assert left([1, 0, 0], {1: 1, 0: 2}) == 0 and left([1, 1], {1: 1, 0: 2}) == 0      # the second joins two
    assert left([1, 1, 0], {1: 1, 0: 2}) == 1 and left([0, 0, 0, 0], {1: 1, 0: 2}) == 1
    assert left([1], {-1: 4}) == 0 and left([1], {-1: 3}) == 1                          # joined, and joined again
    assert left([2, 0], {2: 1, 0: 1}) == 0 and left([-1, -1], {2: 2}) == 0


def test_a_split_hardpoint_holds_three_guns_two_sizes_down():
    def wrong(q): return BOOK.problems("Stock Schooner", {**BOOK.ships["Stock Schooner"], "Weapon 1": "Autocannon A (split)", "Qty": q})
    assert not wrong(3) and wrong(4)                                       # it has one size C hardpoint
    splits = {n: w for n, w in BOOK.weapons.items() if sheets.num(w.get("Guns per hardpoint")) > 1 and w["Kind"] == "Gun"}; assert len(splits) == 40
    for n, w in splits.items():
        gun, z = n[:-10], n[-9]; plain = BOOK.weapons[f"{gun} {z}"]; full = BOOK.weapons[f"{gun} {chr(ord(z) + 2)}"]
        assert abs(3 * w["Price"] - full["Price"]) <= 2 and all(w[k] == plain[k] for k in ("Damage", "Class", "Shots per round", "To-hit bonus"))


def test_smaller_extra_hardpoints():
    def wrong(hull="Stock Clipper", **k): return BOOK.problems(hull, {**BOOK.ships[hull], "Weapon 3": "Autocannon B", "Qty#3": 1, "Battery#3": 0, **k})
    one, two, three = (f"Extra hardpoints, {d} smaller" for d in (1, 2, 3))
    assert wrong() and not wrong(**{two: 1}) and not wrong(**{one: 1}) and wrong(**{three: 1})
    assert any("can have 2" in x for x in wrong(**{one: 1, two: 2}))
    assert any("no hardpoint 2 sizes smaller" in x for x in wrong("Stock Pinnace", **{two: 1}))


def test_each_battery_has_its_own_hardpoints():
    def wrong(**k): return BOOK.problems("Stock Galleon", {**BOOK.ships["Stock Galleon"], **{c.replace("_", "#"): v for c, v in k.items()}})
    assert not wrong() and any("battery 1" in x for x in wrong(Battery_2=1)) and any("batteries 1 to 3" in x for x in wrong(Battery_2=0))
    assert any("battery 2" in x for x in wrong(Qty_2=5)) and not wrong(Qty_2=5, **{"Extra hardpoints, 1 smaller": 1, "Extras in battery": 2})
    assert any("has 3" in x for x in wrong(**{"Extras in battery": 4}))


@pytest.mark.parametrize("foes, most", [(1, 1), (2, 2), (4, 3)])
def test_one_battery_to_a_target(foes, most):
    S, W, names, guns = [], [], [], []
    for side, ship, n in ((0, "Stock Galleon", 1), (1, "Stock Clipper", foes)):
        for _ in range(n): row, g = BOOK.ship(ship, "Everyday crew", side, side, E.CRIPPLE, len(S)); S.append(row); W += g; names.append(f"{ship} {len(S)}"); guns += BOOK.gun_names(ship)
    S, W = np.array(S, np.int64), np.array(W, np.int64); p = T.Match(S, W, DRAFT).start_plan(); p[:, :, E.P_RANGE] = 0; seen = 0
    for seed in range(20):
        log = events(S, W, p, DRAFT, seed, "shot"); out = {(e["round"], e["ship"]) for e in events(S, W, p, DRAFT, seed, "hit") if e["state"]}
        by = {}
        for e in log:
            if e["ship"] == 0: by.setdefault(e["round"], {}).setdefault(e["target"], set()).add(int(W[e["gun"], E.W_BAT]))
        for r, targets in by.items():
            if not any(x == r for x, _ in out): assert all(len(b) == 1 for b in targets.values()), (seed, r, targets)
            seen = max(seen, len(set().union(*targets.values())))
    assert seen == most


def test_two_siege_tubes_fit_on_a_hardpoint():
    fit = lambda **k: BOOK.problems("x", dict(BOOK.ships["Stock Pinnace"], **{**{f"Weapon {j}": None for j in sheets.SLOTS}, "Battery": 0, **k})); points = sum(sum(b.values()) for b in BOOK.batteries(BOOK.hulls[BOOK.ships["Stock Pinnace"]["Hull"]]))
    assert not fit(**{"Weapon 1": "Siege Tube B", "Qty": 2 * points}) and fit(**{"Weapon 1": "Siege Tube B", "Qty": 2 * points + 1})
    assert not fit(**{"Weapon 1": "Rocket Tube B", "Qty": points}) and fit(**{"Weapon 1": "Rocket Tube B", "Qty": points + 1})
    for z in "ABCDEFG": assert BOOK.weapons[f"Siege Tube {z}"]["Price"] * 2 == BOOK.weapons[f"Rocket Tube {z}"]["Price"] and BOOK.weapons[f"Rocket {z}"]["Damage"] == round(.15 * BOOK.weapons[f"Missile {z}"]["Damage"])


def test_siege_tubes_and_rocket_tubes_keep_to_their_own_ammunition():
    G = BOOK.settings(); assert (G[E.G_MSPEED], G[E.G_MPEN], G[E.G_RSPEED], G[E.G_RPEN]) == (1, 0, 3, -6)
    seen = {}
    for tubes, load in ((("Siege Tube B",), dict(Rockets=9)), (("Rocket Tube B",), dict(Missiles=9, Parasites=9)), (("Siege Tube B", "Rocket Tube B"), dict(Rockets=5, Missiles=3, Parasites=2))):
        fitted = {**{f"Weapon {k}": None for k in sheets.SLOTS}, "Weapon 1": tubes[0], "Qty": 1, "Battery": 0, **{f"{k} carried": v for k, v in load.items()}}
        if len(tubes) > 1: fitted.update({"Weapon 2": tubes[1], "Qty#2": 1, "Battery#2": 0})
        a, x = BOOK.ship("Stock Pinnace", "Everyday crew", 0, 0, E.CRIPPLE, 0, fitted); b, y = BOOK.ship("Stock Pinnace", "Everyday crew", 1, 1, E.CRIPPLE, 0)
        S = np.array([a, b], np.int64); W = np.array(x + y, np.int64); m = T.Match(S, W, G, {}, 1); n = 400; out = E.simulate(n, 1, S, W, m.start_plan()[None], G)[2]; seen[len(seen)] = out[0, E.O_LAUNCH] / n, out[0, E.O_ROCKET] / n
    assert seen[0] == seen[1] == (0, 0) and 0 < seen[2][1] <= 5 and seen[2][0] - seen[2][1] <= 5 and seen[2][0] > seen[2][1]
