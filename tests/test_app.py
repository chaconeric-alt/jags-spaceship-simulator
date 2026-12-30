"""Checks that the steps shown in the app are what the engine really did, and that the app answers."""
import collections, json, os, sys, threading, time, urllib.error, urllib.request
import numpy as np
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import app, engine as E, story, tactics as T

A = app.App()
OLD = os.path.join(app.HERE, "docs", "rebalance", "Ships and Battle Setup, old rules.xlsx")
CREW = A.data()["crews"][0]


def ship(name, count=1, engineer=True, goal="cripple", **orders):
    crew = {k: CREW[k] for k in ("pilot", "gunner", "sensors")}; crew["engineer"] = CREW["engineer"] if engineer else {"level": 0}
    return dict(ship=name, count=count, crew=crew, goal=goal, orders=orders)


def random_plans(S, W, G, forced, many=10):
    m = T.Match(S, W, G, forced, 1); rng = np.random.default_rng(1); plans = []
    for _ in range(many):
        p = m.start_plan()
        for g in range(m.n_groups):
            for order, values in m.opts[g].items(): p[g, :, order] = rng.choice(values, E.SITUATIONS)
        plans.append(p)
    return np.stack(plans)


BATTLES = [([ship("Armored Pinnace")], [ship("Laser Pinnace")]), ([ship("Stock Schooner", goal="run")], [ship("Stock Pinnace", 2)]),
           ([ship("Stock Pinnace", engineer=False)], [ship("Stock Drekar", 3)]), ([ship("Stock Man-o-War", goal="board")], [ship("Stock Clipper", 2, goal="escape"), ship("Stock Galleon")])]


@pytest.mark.parametrize("a,b", BATTLES)
def test_steps_match_the_engine(a, b):
    S, W, G, names, guns, forced = A.arrays(a, b, {})
    S[0, E.SUITE] = 1; S[-1, E.ECM] = 2; S[0, E.FLYWHEEL] = 1       # bring in the electronics too
    S[:, E.CAPT] = 4; S[:, E.CAPT_LV] = 2; S[0, E.ASST] = 4; S[0, E.ASST_LV] = 2; S[-1, E.SOLO] = 1; S[:, E.FLARES] = 2; S[:, E.DECOYS] = 3; S[0, E.JAMMER] = 2; S[-1, E.STEALTH] = 1; W[0, E.W_AMMO] = 1
    plans = random_plans(S, W, G, forced); results = collections.Counter()
    for f in range(100):
        t = story.Story(S, W, G, names, guns).tell(9 + f, plans[f % len(plans)])
        assert t["problems"] == []                                  # every roll adds up, every ship's state agrees
        for s in t["steps"]:
            for r in s["rolls"]: assert r["total"] == r["dice"] + sum(v for _, v in r["mods"])
        results[t["result"]] += 1
    wins = E.simulate(100, 9, S, W, plans, G)[0]                    # the same fights, run in bulk
    assert (results[0] + results[4], results[1], results[2], results[3]) == tuple(wins[:4])
    assert results[4] == wins[7]


KINDS = [E.R_TARGETING, E.R_SYSTEMS, E.R_TRACTOR, E.R_HARPOON, E.R_GUNS, E.R_BLIND, E.R_HEAVY]


@pytest.mark.parametrize("a,b", BATTLES)
def test_steps_match_the_engine_with_resisted_attacks(a, b):
    """The same check with every ship's first gun turned into a resisted attack, strong enough to work most of the time."""
    S, W, G, names, guns, forced = A.arrays(a, b, {}); seen = set()
    S[:, E.CAPT] = 4; S[:, E.CAPT_LV] = 2; S[:, E.SUITE] = 1; S[0, E.JAMMER] = 1; S[:, E.FLARES] = 1; S[0, E.ASST] = 4; S[0, E.ASST_LV] = 2; S[-1, E.FIREWALL] = 1
    strong = 5 * S[:, E.DP].max()
    first = [int(np.flatnonzero(W[:, E.W_SHIP] == i)[0]) for i in range(len(S))]
    for k, kind in enumerate(KINDS):
        for n, w in enumerate(first): W[w, [E.W_EFFECT, E.W_INT, E.W_LAUNCH, E.W_KM, E.W_REACH]] = KINDS[(k + n) % 7], strong, 0, 500, 900 if KINDS[(k + n) % 7] == E.R_HARPOON else 3000
        plans = random_plans(S, W, G, forced); teller = story.Story(S, W, G, names, guns)
        for f in range(25):
            t = teller.tell(31 + f, plans[f % len(plans)])
            assert t["problems"] == []
            for s in t["steps"]:
                seen.add(s["k"])
                for r in s["rolls"]: assert r["total"] == r["dice"] + sum(v for _, v in r["mods"])
    assert {"resist", "held", "release", "purge"} <= seen and ("free" in seen or not S[:, E.ENG_LV].all())


def test_every_order_on_the_page_is_accepted():
    """The page's choices for each order, by the numbers it sends."""
    for order, column, values in (("range", E.P_RANGE, T.RANGES + [30]), ("posture", E.P_POST, range(3)), ("engineer", E.P_ENG, range(E.E_FLY2 + 1)), ("gunnery", E.P_GUN, range(2))):
        for v in values: assert A.arrays([dict(ship("Stock Pinnace"), orders={order: str(v)})], [ship("Armored Pinnace")], {})[5][0][column] == v


def test_no_engineer_never_repairs():
    S, W, G, names, guns, forced = A.arrays([ship("Stock Pinnace", engineer=False)], [ship("Armored Pinnace")], {})
    p = random_plans(S, W, G, forced, 1)[0]
    for f in range(50):
        for s in story.Story(S, W, G, names, guns).tell(f, p)["steps"]:
            if s["k"] == "engineer" and s["s"] == 0: assert s["rolls"] == []


@pytest.fixture(scope="module")
def site():
    server, url = app.serve(8300); threading.Thread(target=server.serve_forever, daemon=True).start()
    yield url
    server.shutdown()


def call(url, body=None, **headers):
    q = urllib.request.Request(url, None if body is None else json.dumps(body).encode(), headers)
    with urllib.request.urlopen(q) as r: return json.load(r)


def test_run_and_watch(site):
    job = call(site + "/api/run", dict(mode="spread", a=[ship("Stock Pinnace")], b=[ship("Stock Drekar"), ship("Armored Pinnace")], fights=200, adaptive=False, seed=5))
    while job["state"] in ("waiting", "running"): time.sleep(.2); job = call(f"{site}/api/job/{job['id']}")
    assert job["state"] == "done" and len(job["results"]) == 2
    for k, r in enumerate(job["results"]):
        assert r["a"] + r["b"] + r["none"] + r["ran"] == 200
        t = call(site + "/api/replay", dict(job=job["id"], battle=k, want="b", after=-1))
        assert t["result"] == 2 and t["problems"] == [] and "ROUND 1" in t["text"]


def test_mistakes_are_explained(site):
    for body in (dict(a=[], b=[]), dict(a=[ship("Nope")], b=[ship("Armored Pinnace")]), dict(a=[ship("Armored Pinnace", 99)], b=[ship("Armored Pinnace")])):
        with pytest.raises(urllib.error.HTTPError) as e: call(site + "/api/run", body)
        assert e.value.code == 400


def test_other_websites_are_refused(site):
    with pytest.raises(urllib.error.HTTPError) as e: call(site + "/api/data", Origin="http://example.com")
    assert e.value.code == 403


def test_converging_courses_tick_box():
    a, b = [ship("Stock Pinnace")], [ship("Armored Pinnace")]; rules = lambda **k: A.arrays(a, b, k)[2][[E.G_LINE, E.G_TRACK]].tolist()
    assert rules() == [0, 0] and rules(converge=False) == [0, 0] and rules(converge=True) == [3, 3] and A.data()["converge"] is False


def test_the_page_says_which_pace_rules_are_on():
    d = A.data(); assert d["start"] == 6 and "adds up to 16" in d["pace"] and "gives up" not in d["pace"] and "several batteries" in d["pace"] and not any(s["problems"] for s in d["ships"])
    A.book.rules["Fleets give up from this many ships"] = 3
    try: assert "3 or more ships" in A.pace()
    finally: del A.book.rules["Fleets give up from this many ships"]


def test_guns_are_named_with_their_battery():
    _, W, _, _, guns, _ = A.arrays([ship("Stock Galleon")], [ship("Stock Clipper", 2)], {})
    assert guns[0] == "Autocannon E, battery 1" and guns[10] == "Autocannon C, battery 3" and guns[11] == "Autocannon D" and len(guns) == len(W)


def test_a_sheet_with_the_old_rules_still_fights():
    old = A.book
    try:
        A.book = app.sheets.Book(OLD); d = A.data(); assert d["parts"] is None and d["start"] == 10 and d["pace"] == "" and len(d["ships"]) == 23
        S, W, G, names, guns, forced = A.arrays([ship("The Last Minute")], [ship("Night Raid")], {}); assert story.Story(S, W, G, names, guns).tell(1, T.Match(S, W, G, forced, 1).start_plan())["problems"] == []
        for f in (lambda: A.design(dict(copy="Night Raid")), lambda: A.save_design({})):
            with pytest.raises(app.Problem, match="old rules"): f()
    finally: A.book = old
