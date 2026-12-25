"""Checks that the steps shown in the app are what the engine really did, and that the app answers."""
import collections, json, os, sys, threading, time, urllib.error, urllib.request
import numpy as np
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import app, engine as E, story, tactics as T

A = app.App()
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


BATTLES = [([ship("The Last Minute")], [ship("Night Raid")]), ([ship("Easy Does It", goal="run")], [ship("Bubblenaut", 2)]),
           ([ship("Butterfly Bullet", engineer=False)], [ship("Proxima Raider", 3)]), ([ship("Malice Maybe", goal="board")], [ship("Bananarama", goal="escape")])]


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


def test_no_engineer_never_repairs():
    S, W, G, names, guns, forced = A.arrays([ship("The Last Minute", engineer=False)], [ship("Night Raid")], {})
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
    job = call(site + "/api/run", dict(mode="spread", a=[ship("The Last Minute")], b=[ship("Proxima Raider"), ship("Night Raid")], fights=200, adaptive=False, seed=5))
    while job["state"] in ("waiting", "running"): time.sleep(.2); job = call(f"{site}/api/job/{job['id']}")
    assert job["state"] == "done" and len(job["results"]) == 2
    for k, r in enumerate(job["results"]):
        assert r["a"] + r["b"] + r["none"] + r["ran"] == 200
        t = call(site + "/api/replay", dict(job=job["id"], battle=k, want="b", after=-1))
        assert t["result"] == 2 and t["problems"] == [] and "ROUND 1" in t["text"]


def test_mistakes_are_explained(site):
    for body in (dict(a=[], b=[]), dict(a=[ship("Nope")], b=[ship("Night Raid")]), dict(a=[ship("Night Raid", 99)], b=[ship("Night Raid")])):
        with pytest.raises(urllib.error.HTTPError) as e: call(site + "/api/run", body)
        assert e.value.code == 400


def test_other_websites_are_refused(site):
    with pytest.raises(urllib.error.HTTPError) as e: call(site + "/api/data", Origin="http://example.com")
    assert e.value.code == 403
