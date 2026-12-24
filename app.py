"""JAGS spaceship combat viewer: a small web app that runs on this computer only.

  python app.py            starts it and opens the browser
  python app.py --no-browser --port 8010
"""
import argparse, collections, io, json, os, queue, random, sys, threading, time, traceback, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
import numpy as np
import engine as E, sheets, story, tactics as T

HERE = os.path.dirname(os.path.abspath(__file__))
SHIPPED = os.path.join(HERE, "Ships and Battle Setup.xlsx")
OWN = os.path.join(HERE, "My ships.xlsx")          # a sheet loaded from the app is kept here
MAX_SHIPS, MAX_FIGHTS = 12, 200_000
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}
GOALS = {"cripple": E.CRIPPLE, "run": E.CRIPPLE_OR_RUN, "escape": E.ESCAPE, "board": E.BOARD}
num = sheets.num


class Problem(Exception):
    """Something the person can fix. The message is shown as it is."""


def whole(v, low, high, what):
    try: n = int(v)
    except (TypeError, ValueError): raise Problem(f"{what} needs a whole number.")
    if not low <= n <= high: raise Problem(f"{what} must be from {low:,} to {high:,}.")
    return n


class App:
    def __init__(self):
        self.lock = threading.Lock()
        self.jobs = collections.OrderedDict(); self.fights = {}; self.todo = queue.Queue(); self.known = collections.OrderedDict()
        self.ready = False; self.serial = 0
        self.book_name = "Ships and Battle Setup.xlsx"
        try:
            self.book = sheets.Book(OWN) if os.path.exists(OWN) else sheets.Book(SHIPPED)
            if os.path.exists(OWN): self.book_name = "My ships.xlsx"
        except (Exception, SystemExit):
            print('"My ships.xlsx" could not be read, so the ships that came with the app are in use.')
            self.book = sheets.Book(SHIPPED)

    # ---- the ship list ---------------------------------------------------------
    def data(self):
        b = self.book; ships = []
        for name, s in b.ships.items():
            guns = []
            for k in range(1, 5):
                x = "" if k == 1 else f"#{k}"; w = s.get(f"Weapon {k}")
                if not w or w not in b.weapons: continue
                q = b.weapons[w]
                guns.append(dict(name=w, qty=num(s.get("Qty" + x), 1), battery=num(s.get("Battery" + x)), damage=num(q["Damage"]), type=q["Type"], rof=num(q["Shots per round"], 1),
                                 km=num(q["Km per -1 to hit"]), bonus=num(q["To-hit bonus"]), recharge=num(q.get("Rounds to recharge")), shots=num(q.get("Shots per battle")), launcher=q["Kind"] == "Launcher"))
            gear = [g for g in ("MIL Hardening", "Shield Recharge", "Sensor Suite", "Flywheel", "Capacitor") if s.get(g) == "Yes"]
            if num(s.get("ECM level")): gear.append(f"ECM {num(s['ECM level'])}")
            if s.get("Flare Canister") == "Yes": gear.append(f"Flare Canister with {num(s.get('Flares carried'))}")
            if num(s.get("Nitro charges")): gear.append(f"Nitro x{num(s['Nitro charges'])}")
            ships.append(dict(name=name, hull=s["Hull"], armor=s["Armor"], shield=s.get("Shield") or "None", price=num(s["Total price"]), dp=num(s["DP"]), bp=num(s["Buffer Points"]), field=num(s["Power Field"]),
                              dr=num(s["Armor DR"]), pen=num(s["PEN Def"]), move=num(s["Move limit"]), off=num(s["Off limit"]), dfn=num(s["Def limit"]), missiles=num(s["Missiles carried"]),
                              rockets=num(s["Rockets carried"]), guns=guns, gear=gear, notes=s.get("Notes") or "", problems=b.problems(name)))
        crews = []
        for name, c in b.crews.items():
            one = lambda who, d=None: dict(bonus=num(c.get(who + " bonus")), level=num(c.get(who + " level")), rea=num(c.get(who + " REA"), 12), init=num(c.get(who + " initiative"), 2))
            extra = lambda who: one(who) if num(c.get(who + " level")) else dict(one(who), bonus=4)      # what to offer if one is added
            each = [one(f"Gunner {k}") for k in range(1, 5) if c.get(f"Gunner {k} bonus") is not None]
            crews.append(dict(name=name, pilot=one("Pilot"), gunner=one("Gunner"), engineer=one("Engineer"), sensors=one("Sensor Ops"), gunners=each,
                              captain=extra("Captain"), assistant=extra("Assistant"), alone=c.get("One-person") == "Yes"))
        opponents = [dict(name=o["Opponent"], ship=o["Ship"], count=num(o.get("How many"), 1), about=o.get("What it tests") or "") for o in b.opponents if o["Ship"] in b.ships]
        return dict(ships=ships, crews=crews, opponents=opponents, start=num(b.setup.get("Starting distance (ticks)"), 10), book=self.book_name, own=self.book_name != "Ships and Battle Setup.xlsx",
                    version=E.VERSION, ready=self.ready)

    def load(self, raw):
        try: book = sheets.Book(io.BytesIO(raw))
        except SystemExit as e: raise Problem(str(e))
        except Exception: raise Problem("That file is not a copy of the ships spreadsheet. In Google Sheets choose File > Download > Microsoft Excel (.xlsx).")
        with open(OWN, "wb") as f: f.write(raw)
        self.book, self.book_name = book, "My ships.xlsx"

    def reset(self):
        """Back to the ships that came with the app. The loaded sheet is kept under another name."""
        self.book = sheets.Book(SHIPPED); self.book_name = "Ships and Battle Setup.xlsx"
        if os.path.exists(OWN): os.replace(OWN, os.path.join(HERE, "My ships (not in use).xlsx"))

    # ---- setting up a battle ------------------------------------------------------
    def arrays(self, a, b, ask):
        """Engine arrays for two lists of ships as the page sends them."""
        S, W, names, guns, forced = [], [], [], [], {}
        for g, q in enumerate(a + b):
            side = int(g >= len(a)); name = q.get("ship")
            if name not in self.book.ships: raise Problem(f'There is no ship called "{name}" in the list.')
            crew = q.get("crew") or {}; change = {}
            def skill(who, key, extra=()):
                c = crew.get(key) or {}
                change[f"{who} bonus"] = whole(c.get("bonus"), -5, 20, f"{who} skill"); change[f"{who} level"] = whole(c.get("level"), 1, 4, f"{who} level")
                for field, column in extra: change[f"{who} {column}"] = whole(c.get(field), 0 if field == "rea" else -5, 40, f"{who} {column}")
            skill("Pilot", "pilot", [("rea", "REA")]); skill("Gunner", "gunner", [("rea", "REA"), ("init", "initiative")]); skill("Sensor Ops", "sensors")
            for k in range(1, 5): change[f"Gunner {k} bonus"] = None
            for k, c in enumerate(crew.get("gunners") or [], 1):
                for field, column, lo, hi in (("bonus", "bonus", -5, 20), ("level", "level", 1, 4), ("rea", "REA", 0, 40), ("init", "initiative", -5, 20)):
                    change[f"Gunner {k} {column}"] = whole(c.get(field), lo, hi, f"Gunner {k} {column}")
            aboard = bool((crew.get("engineer") or {}).get("level"))
            if aboard: skill("Engineer", "engineer")
            else: change["Engineer bonus"] = change["Engineer level"] = 0
            for who, key in (("Captain", "captain"), ("Assistant", "assistant")):
                if (crew.get(key) or {}).get("level") and (aboard or who == "Captain"): skill(who, key)
                else: change[f"{who} bonus"] = change[f"{who} level"] = 0
            change["One-person"] = "Yes" if crew.get("alone") else "No"
            o = q.get("orders") or {}; f = {}
            if o.get("range") not in (None, "", "auto"): f[E.P_RANGE] = whole(o["range"], 0, 30, "Range to hold")
            for key, column, top in (("posture", E.P_POST, 2), ("engineer", E.P_ENG, 5), ("gunnery", E.P_GUN, 1)):
                if o.get(key) not in (None, "", "auto"): f[column] = whole(o[key], 0, top, key.title())
            if not aboard: f[E.P_ENG] = E.E_NONE; f[E.P_FIX] = E.NEVER
            forced[g] = f; goal = GOALS.get(q.get("goal") or "cripple", E.CRIPPLE)
            count = whole(q.get("count", 1), 1, MAX_SHIPS, "The number of ships")
            again = sum(z.get("ship") == name for z in a + b) > 1
            for k in range(count):
                row, gs = self.book.ship(name, next(iter(self.book.crews)), side, g, goal, len(S), None, change)
                S.append(row); W += gs
                names.append(name + (f" {k + 1}" if count > 1 else "") + (f" ({'AB'[side]})" if again else ""))
            guns += self.book.gun_names(name) * count
        if len(S) > MAX_SHIPS: raise Problem(f"A battle can have up to {MAX_SHIPS} ships.")
        for k in range(len(names)):                 # the same ship twice on one side still needs two names
            if names.count(names[k]) > 1:
                n = names[k]; same = [j for j in range(len(names)) if names[j] == n]
                for c, j in enumerate(same, 1): names[j] = f"{n} #{c}"
        G = self.book.settings()
        G[E.G_START] = whole(ask.get("start", 10), 0, 40, "Starting distance"); G[E.G_MAX] = whole(ask.get("max_rounds", 100), 1, 500, "The round limit")
        G[E.G_CHARGED] = int(bool(ask.get("charged")))
        return np.array(S, np.int64), np.array(W, np.int64).reshape(-1, len(E.MOUNT)), G, names, guns, forced

    def ask(self, q):
        """Checks a request, then queues it. Returns the job's number."""
        a, b = q.get("a") or [], q.get("b") or []
        if not a or not b: raise Problem("Pick at least one ship for each side.")
        n = whole(q.get("fights", 1), 1, MAX_FIGHTS, "The number of fights")
        seed = q.get("seed"); seed = random.randrange(1, 1_000_000) if seed in (None, "") else whole(seed, 0, 2_000_000_000, "The random seed")
        pairs = [(a, [x]) for x in b] if q.get("mode") == "spread" else [(a, b)]
        ready = [self.arrays(x, y, q) for x, y in pairs]
        with self.lock:
            self.serial += 1; job = dict(id=self.serial, state="waiting", results=[], total=len(pairs), mode=q.get("mode"), fights=n, seed=seed, began=time.time(), error=None)
            self.jobs[self.serial] = job
            while len(self.jobs) > 20: old, _ = self.jobs.popitem(last=False); self.fights.pop(old, None)
            self.fights[job["id"]] = []
        self.todo.put((job, ready, [y for _, y in pairs], n, seed, bool(q.get("adaptive", True))))
        return job

    # ---- the one worker that runs battles ---------------------------------------------
    def work(self):
        try: self.warm_up()
        except Exception: traceback.print_exc()
        self.ready = True; print("Ready.", flush=True)
        while True:
            job, ready, foes, n, seed, adaptive = self.todo.get()
            job["state"] = "running"
            try:
                for arrays, foe in zip(ready, foes): job["results"].append(self.battle(job, arrays, foe, n, seed, adaptive))
                job["state"] = "done"
            except Exception as e:
                traceback.print_exc(); job["state"] = "failed"; job["error"] = f"The battle stopped with an error: {e}"

    def warm_up(self):
        """The first run on a computer turns the engine into machine code, which takes a while."""
        name = next(iter(self.book.ships)); side = [dict(Ship=name, Side=s) for s in "AB"]
        S, W, names, _ = self.book.battle(side); m = T.Match(S, W, self.book.settings(), None, 1); p = m.start_plan()
        E.simulate(16, 1, S, W, p[None], m.G); story.Story(S, W, m.G, names, [""] * len(W)).tell(1, p)

    def battle(self, job, arrays, foe, n, seed, adaptive):
        S, W, G, names, guns, forced = arrays; m = T.Match(S, W, G, forced, 1)
        key = (S.tobytes(), W.tobytes(), G.tobytes(), repr(sorted((g, sorted(f.items())) for g, f in forced.items())), adaptive)
        if key not in self.known:                 # captains work out their tactics once for each match-up
            self.known[key] = m.solve(adaptive=adaptive, final=16, **({} if adaptive else dict(rounds=4, quick=200, careful=800)))
            while len(self.known) > 60: self.known.popitem(last=False)
        r = self.known[key]; stack = r["stack"]
        wins, length, out = E.simulate(n, seed, S, W, stack, G)
        self.fights[job["id"]].append((story.Story(S, W, G, names, guns), stack, seed, n))
        half = lambda share: int(np.searchsorted(np.cumsum(length), share * n))
        none, a, b, ran, away, boarded, parted, both = (int(x) for x in wins)
        ships = []
        for i in range(len(S)):
            o = out[i]; per = lambda x, y: float(x / y) if y else None
            ships.append(dict(name=names[i], side=int(S[i, E.SIDE]), dp=int(S[i, E.DP]), bp=int(S[i, E.BP]), field=int(S[i, E.FIELD]), start=0 if S[i, E.SIDE] == 0 else int(G[E.G_START]),
                              survived=float(o[E.O_SURV] / n), escaped=float(o[E.O_ESC] / n), shots=float(o[E.O_SHOT] / n), hit=per(o[E.O_HIT], o[E.O_SHOT]), dealt=float(o[E.O_DEALT] / n),
                              taken=float(o[E.O_TAKEN] / n), range=per(o[E.O_RSUM], o[E.O_RN]), disrupted=per(o[E.O_DR], o[E.O_DN]), launched=float(o[E.O_LAUNCH] / n),
                              missile_hit=per(o[E.O_MHIT], o[E.O_LAUNCH]), ran=float(o[E.O_RAN] / n), near=float(o[E.O_NEAR] / n), fuel=float(o[E.O_FUEL] / n), nitro=float(o[E.O_NITRO] / n), flares=float(o[E.O_FLARE] / n)))
        orders = [dict(ship=names[next(i for i in range(len(S)) if S[i, E.GROUP] == g)], side=k, text=T.advice(S, r["plans"][k], g, m.sits[k]).replace(", nothing, never stop to repair", ", no engineer").replace(", nothing", ", engineer only repairs")) for k in (0, 1) for g in m.side_groups[k]]
        return dict(a=a, b=b, none=none, ran=ran, away=away, boarded=boarded, parted=parted, both=both, n=n, rounds=float((length * np.arange(len(length))).sum() / n), median=half(.5), low=half(.1), high=half(.9),
                    length=[int(x) for x in length], near=float(max(s["near"] for s in ships)), ships=ships, orders=orders, unsettled=round(100 * float(max(r["gain"])), 1),
                    foe=", ".join(f"{q.get('count', 1)}x {q['ship']}" if int(q.get("count", 1)) > 1 else q["ship"] for q in foe))

    def replay(self, q):
        """One of a run's fights in full. `want` looks for the first fight with that result."""
        fights = self.fights.get(q.get("job"))
        if not fights: raise Problem("That run is no longer in memory. Run it again to watch it.")
        teller, stack, seed, n = fights[whole(q.get("battle", 0), 0, len(fights) - 1, "The battle")]
        f = whole(q.get("fight", 0), 0, n - 1, "The fight number")
        if q.get("want") is not None:
            want = {"a": (1,), "b": (2,), "draw": (0, 3, 4)}.get(q["want"], ()); quiet = E.new_log(); out = np.zeros((len(teller.S), len(E.OUT)), np.int64)
            for k in range(n):
                f = (whole(q.get("after", -1), -1, n, "The fight number") + 1 + k) % n
                if E.fight(seed + f, teller.S, teller.W, stack[f % len(stack)], teller.G, out, quiet)[0] in want: break
            else: raise Problem("No fight in this run ended that way.")
        # a Story keeps its place while it works, so each request gets its own
        t = story.Story(teller.S, teller.W, teller.G, teller.names, teller.gun_name).tell(seed + f, stack[f % len(stack)])
        t.update(fight=f, of=n, seed=seed + f, phases=story.PHASES)
        t["text"] = story.as_text(t, f"{' v '.join(', '.join(nm for i, nm in enumerate(teller.names) if teller.S[i, E.SIDE] == k) for k in (0, 1))}\nFight {f + 1} of {n}, seed {seed + f}, simulator {E.VERSION}")
        return t


class Handler(BaseHTTPRequestHandler):
    app = None; hosts = ()
    protocol_version = "HTTP/1.1"

    def log_message(self, *a): pass

    def send(self, code, body, kind="application/json"):
        raw = body if isinstance(body, bytes) else json.dumps(body, separators=(",", ":"), default=lambda x: x.item()).encode()
        self.send_response(code); self.send_header("Content-Type", kind + "; charset=utf-8"); self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store"); self.send_header("X-Content-Type-Options", "nosniff"); self.end_headers(); self.wfile.write(raw)

    def allowed(self):
        """Only pages this app served may use it, so other websites cannot reach it through the browser."""
        origin = self.headers.get("Origin")
        if self.headers.get("Host") in self.hosts and (origin is None or urlparse(origin).netloc in self.hosts): return True
        self.close_connection = True; self.send(403, dict(error="This address is not allowed.")); return False

    def do_GET(self):
        if not self.allowed(): return
        path = urlparse(self.path).path
        if path == "/api/data": return self.send(200, self.app.data())
        if path == "/api/status": return self.send(200, dict(ready=self.app.ready))
        if path.startswith("/api/job/"):
            job = self.app.jobs.get(int(path[9:])) if path[9:].isdigit() else None
            return self.send(200, dict(job, elapsed=time.time() - job["began"])) if job else self.send(404, dict(error="That run is no longer in memory."))
        name = "index.html" if path == "/" else path[1:]
        if name in os.listdir(os.path.join(HERE, "ui")):
            with open(os.path.join(HERE, "ui", name), "rb") as f: return self.send(200, f.read(), TYPES.get(os.path.splitext(name)[1], "application/octet-stream"))
        self.send(404, dict(error="Not found."))

    def do_POST(self):
        if not self.allowed(): return
        size = int(self.headers.get("Content-Length") or 0)
        if size > 20_000_000: self.close_connection = True; return self.send(413, dict(error="That file is too big."))
        raw = self.rfile.read(size)
        try:
            if self.path == "/api/sheet": self.app.load(raw); return self.send(200, self.app.data())
            if self.path == "/api/reset": self.app.reset(); return self.send(200, self.app.data())
            q = json.loads(raw or b"{}")
            if self.path == "/api/run": return self.send(200, self.app.ask(q))
            if self.path == "/api/replay": return self.send(200, self.app.replay(q))
            self.send(404, dict(error="Not found."))
        except (Problem, SystemExit) as e: self.send(400, dict(error=str(e)))
        except Exception as e: traceback.print_exc(); self.send(500, dict(error=f"Something went wrong: {e}"))


def serve(port=8010):
    """Starts the app on the first free port from `port`. Returns the server and its address."""
    for p in range(port, port + 20):
        try: server = ThreadingHTTPServer(("127.0.0.1", p), Handler); break
        except OSError: continue
    else: raise SystemExit("No free port was found. Close other copies of the app and try again.")
    Handler.hosts = (f"127.0.0.1:{p}", f"localhost:{p}"); Handler.app = App()
    threading.Thread(target=Handler.app.work, daemon=True).start()
    return server, f"http://127.0.0.1:{p}"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8010); ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args(); server, url = serve(args.port)
    print(f"The combat viewer is at {url}\nKeep this window open while you use it. Close it to stop.\nGetting the engine ready (up to a minute the first time)...", flush=True)
    if not args.no_browser: webbrowser.open(url)
    try: server.serve_forever()
    except KeyboardInterrupt: sys.exit(0)
