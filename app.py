"""JAGS spaceship combat viewer: a small web app that runs on this computer only.

  python app.py            starts it and opens the browser
  python app.py --no-browser --port 8010
"""
import argparse, collections, io, json, os, queue, random, shutil, sys, threading, time, traceback, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
import numpy as np
import design as D, engine as E, shared, sheets, story, tactics as T, trial
from design import Problem

HERE = os.path.dirname(os.path.abspath(__file__))
SHIPPED = os.path.join(HERE, "Ships and Battle Setup.xlsx")
OWN = os.path.join(HERE, "My ships.xlsx")          # the ships in use, when they are not just the ones above
SETTINGS = os.path.join(HERE, "My settings.json")  # the link to a shared list; it stays on this computer
MAX_SHIPS, MAX_FIGHTS = 12, 200_000
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".gs": "text/plain"}
GOALS = {"cripple": E.CRIPPLE, "run": E.CRIPPLE_OR_RUN, "escape": E.ESCAPE, "board": E.BOARD}
OLD = "This ships spreadsheet has the old rules and prices, which the designer no longer uses. You can still fight with its ships. Get the latest ships, load a newer spreadsheet, or choose “Use the original ships”."
num = sheets.num


def whole(v, low, high, what):
    try: n = int(v)
    except (TypeError, ValueError): raise Problem(f"{what} needs a whole number.")
    if not low <= n <= high: raise Problem(f"{what} must be from {low:,} to {high:,}.")
    return n


class App:
    def __init__(self):
        self.lock = threading.Lock()
        self.jobs = collections.OrderedDict(); self.fights = {}; self.todo = queue.Queue(); self.known = collections.OrderedDict()
        self.ready = False; self.serial = 0; self.said = ""
        self.changing = threading.RLock()                 # one change to the ship list at a time
        self.shipped = self.book = sheets.Book(SHIPPED)
        try:
            with open(SETTINGS, encoding="utf-8") as f: self.settings = json.load(f)
        except (OSError, ValueError): self.settings = {}
        try:
            if os.path.exists(OWN): self.book = sheets.Book(OWN)
        except (Exception, SystemExit): print('"My ships.xlsx" could not be read, so the ships that came with the app are in use.')

    # ---- the ship list ---------------------------------------------------------
    def card(self, name, s, book=None):
        """What the page shows for one ship."""
        b = book or self.book
        guns = []
        for k in sheets.SLOTS:
            x = "" if k == 1 else f"#{k}"; w = s.get(f"Weapon {k}")
            if not w or w not in b.weapons: continue
            q = b.weapons[w]
            guns.append(dict(name=w, qty=num(s.get("Qty" + x), 1), battery=num(s.get("Battery" + x)), damage=num(q["Damage"]), type=q["Type"], rof=num(q["Shots per round"], 1),
                             km=num(q["Km per -1 to hit"]), bonus=num(q["To-hit bonus"]), recharge=num(q.get("Rounds to recharge")), shots=num(q.get("Shots per battle")), launcher=q["Kind"] == "Launcher", effect=q.get("Effect") or "", intensity=num(q.get("Intensity")), reach=num(q.get("Max range (km)"))))
        gear = [f"{n} {num(s[c])}" for c, n in (("Hardening level", "Hull hardening"), ("Engine level", "Engine upgrade")) if num(s.get(c))]
        if num(s.get("Missile Screen")): gear.append(f"Missile Screen, {num(s['Missile Screen'])} a round")
        gear += [g for g in ("MIL Hardening", "Shield Recharge", "Sensor Suite", "Flywheel", "Capacitor", "Stealth Hull", "Search Drone", "Computer Firewall", "Anti-Grapple", "EMP Shielding", "Aggressive Grappler", "Boarding Penetrator", "Security System", "Deep Stealth", "Polymer shell", "Defense radar", "Data link") if s.get(g) == "Yes"]
        if num(s.get("ECM level")): gear.append(f"ECM {num(s['ECM level'])}")
        if num(s.get("Jammer level")): gear.append(f"Jammer {num(s['Jammer level'])}")
        if num(s.get("Decoys carried")): gear.append(f"Decoys x{num(s['Decoys carried'])}")
        if num(s.get("Parasites carried")): gear.append(f"Parasites x{num(s['Parasites carried'])}")
        if num(s.get("Marines")): gear.append(f"Marines x{num(s['Marines'])}")
        if s.get("Flare Canister") == "Yes": gear.append(f"Flare Canister with {num(s.get('Flares carried'))}")
        if num(s.get("Extra fuel")): gear.append(f"Extra fuel x{num(s['Extra fuel'])}")
        if num(s.get("Nitro charges")): gear.append(f"Nitro x{num(s['Nitro charges'])}")
        return dict(name=name, hull=s["Hull"], batteries=len(b.batteries(b.hulls.get(s["Hull"], {}))), engine=num(s.get("Engine SP")), armor=s["Armor"], shield=s.get("Shield") or "None", price=num(s["Total price"]), dp=num(s["DP"]), bp=num(s["Buffer Points"]), field=num(s["Power Field"]),
                          dr=num(s["Armor DR"]), pen=num(s["PEN Def"]), move=num(s["Move limit"]), off=num(s["Off limit"]), dfn=num(s["Def limit"]), missiles=num(s["Missiles carried"]),
                          rockets=num(s["Rockets carried"]), guns=guns, gear=gear, notes=s.get("Notes") or "", problems=b.problems(name, s), wound=num(s["Minor wound at"]), design=D.is_design(s), local=self.local(name, s))

    def data(self):
        b = self.book; ships = [self.card(n, s) for n, s in b.ships.items()]
        crews = []
        for name, c in b.crews.items():
            one = lambda who, d=None: dict(bonus=num(c.get(who + " bonus")), level=num(c.get(who + " level")), rea=num(c.get(who + " REA"), 12), init=num(c.get(who + " initiative"), 2))
            extra = lambda who: one(who) if num(c.get(who + " level")) else dict(one(who), bonus=4)      # what to offer if one is added
            each = [one(f"Gunner {k}") for k in range(1, 5) if c.get(f"Gunner {k} bonus") is not None]
            crews.append(dict(name=name, pilot=one("Pilot"), gunner=one("Gunner"), engineer=one("Engineer"), sensors=dict(one("Sensor Ops"), rea=num(c.get("Sensor Ops REA"), 10)), gunners=each,
                              captain=extra("Captain"), assistant=extra("Assistant"), alone=c.get("One-person") == "Yes"))
        opponents = [dict(name=o["Opponent"], ship=o["Ship"], count=num(o.get("How many"), 1), about=o.get("What it tests") or "") for o in b.opponents if o["Ship"] in b.ships]
        return dict(ships=ships, crews=crews, opponents=opponents, start=num(b.setup.get("Starting distance (ticks)"), 10), converge=bool({"G_LINE", "G_TRACK"} & {sheets.RULES[k][0] for k, v in b.rules.items() if num(v)}), pace=self.pace(), **self.source(), parts=self.parts(), trial=self.trial(), version=E.VERSION, ready=self.ready)

    def trial(self):
        """The trial rules this ship list can use. The page shows them only when its switch is on."""
        t = trial.book(self.book); return dict(trial.offer(t, lambda n, s: dict(self.card(n, s, t), problems=[])), defects=trial.faults())

    def pace(self):
        """What the spreadsheet's Rules tab changes about when a ship or a fleet is out, in words."""
        G = self.book.settings(); out, few = int(G[E.G_FIGHT_ON]), int(G[E.G_GIVE_UP]); said = []
        if out: said.append(f"A ship is out once its disruption adds up to {out}.")
        if few: said.append(f"A side of {few} or more ships gives up once over half are out.")
        if any(len(self.book.batteries(h)) > 1 for h in self.book.hulls.values()): said.append("A ship with several batteries can fire only one of them at each enemy in a round.")
        return " ".join(said)

    def parts(self):
        """The hulls and weapons a ship can be built from. What else fits depends on the hull, and comes with each design."""
        b = self.book
        if not b.by_class: return None           # a sheet from before the prices by class
        return dict(hulls=[dict(name=n, price=num(h["Price"]), tons=num(h["Tons"]), dp=num(h["DP"]), cargo=num(h.get("Cargo (tons)")), hardpoints=num(h["Hardpoints"]), sizes=h.get("Hardpoint sizes") or "", turrets=num(h.get("Point defense turrets")),
                                crew=num(h.get("Min crew")), full=num(h.get("Full crew")), move=num(h["Max Move"]), off=num(h["Max Off"]), dfn=num(h["Max Def"]), engine=num(h.get("Free SP")), cls=h["Class"], size=b.size(h)) for n, h in b.hulls.items()],
                    weapons=[dict(name=n, price=num(w["Price"]), damage=num(w["Damage"]), type=w["Type"] or "", rof=num(w["Shots per round"], 1), km=num(w["Km per -1 to hit"]), bonus=num(w["To-hit bonus"]), launcher=w["Kind"] == "Launcher", fires=w.get("Fires") or "", salvo=num(w.get("Missiles per launch")),
                                  points=num(w.get("Hardpoints"), 1), recharge=num(w.get("Rounds to recharge")), shots=num(w.get("Shots per battle")), effect=w.get("Effect") or "", intensity=num(w.get("Intensity")), reach=num(w.get("Max range (km)")), size=b.size(w), turret=D.is_turret(b, n), split=num(w.get("Guns per hardpoint"), 1),
                                  military="(military)" in n, lance=int(b.lance_extra(n)) if sheets.LANCE in n else 0, strip=num(w.get("Extra field damage %"))) for n, w in b.weapons.items() if w["Kind"] != "Ammo"],
                    letters="ABCDEFG")

    def source(self):
        """Where the ships come from, for the top of the page."""
        link = self.settings.get("link"); plain = lambda b: {n: s for n, s in b.ships.items() if not D.is_design(s)}
        own = not link and (plain(self.book) != plain(self.shipped) or self.book.weapons != self.shipped.weapons)
        s = link and dict(link=link, saves=shared.kind(link) == "app", direct=self.settings.get("direct", True), sheet=self.settings.get("sheet") or "", when=self.settings.get("when"),
                          download=shared.export(self.settings["sheet"]) if self.settings.get("sheet") else "")
        return dict(book="Shared Google Sheet" if link else "My ships.xlsx" if own else "Ships that came with the viewer" + (", and your designs" if any(map(D.is_design, self.book.ships.values())) else ""), own=own, shared=s or None)

    def local(self, name, s):
        """A design that is on this computer but not in the shared list."""
        return bool(self.settings.get("link")) and D.is_design(s) and name not in self.settings.get("names", [])

    def raw(self):
        with open(OWN if os.path.exists(OWN) else SHIPPED, "rb") as f: return f.read()

    def keep(self, path, raw):
        try:
            with open(path + ".new", "wb") as f: f.write(raw)
            os.replace(path + ".new", path)
        except OSError: raise Problem(f"{os.path.basename(path)} could not be written. If it is open in another program, close it there and try again.")

    def remember(self, **what):
        new = {k: v for k, v in {**self.settings, **what}.items() if v is not None}; self.keep(SETTINGS, json.dumps(new, indent=1).encode()); self.settings = new

    def install(self, raw, names=None, **what):
        """Puts a spreadsheet to use, and says in `said` what the person should know about it. Designs that exist only on this computer are carried over to it. `names` are the ships in the shared list."""
        self.said = ""
        try: book = sheets.Book(io.BytesIO(raw))
        except SystemExit as e: raise Problem(str(e))
        except Exception: raise Problem("That file is not a copy of the ships spreadsheet. In Google Sheets choose File > Download > Microsoft Excel (.xlsx).")
        was = self.settings.get("names", []); lost = []; moved = book.by_class and not self.book.by_class; names = list(book.ships) if names else None
        for n, s in self.book.ships.items():
            if not D.is_design(s) or n in book.ships or n in was: continue
            try: raw = D.write(raw, n, D.row(book, D.clean(book, D.from_ship(self.book, n))))
            except (Problem, KeyError): lost.append(n)
        if moved and lost:                         # designs under the old prices cannot be built under the new ones
            self.keep(os.path.join(HERE, "My ships (old rules).xlsx"), self.raw())
            self.said = f"The ships now follow the new rules and prices. {', '.join(lost)} {'was' if len(lost) == 1 else 'were'} designed under the old ones, so {'it is' if len(lost) == 1 else 'they are'} no longer in the list. {'It is' if len(lost) == 1 else 'They are'} still in “My ships (old rules).xlsx”, in the viewer's app folder."; lost = []
        if lost: raise Problem(f"Your design {lost[0]} uses parts that spreadsheet does not have, so nothing was changed. Delete the design first if you no longer need it.")
        book = sheets.Book(io.BytesIO(raw)); self.keep(OWN, raw); self.book = book; self.remember(names=names, **what)

    def load(self, raw):
        with self.changing: self.install(raw, bool(self.settings.get("link")), **(dict(when=time.time()) if self.settings.get("link") else {}))

    def reset(self):
        """Back to the ships that came with the app, with any designs made here. The loaded sheet is kept under another name."""
        with self.changing:
            if os.path.exists(OWN): shutil.copy(OWN, os.path.join(HERE, "My ships (not in use).xlsx"))
            with open(SHIPPED, "rb") as f: self.install(f.read())

    # ---- the shared list -----------------------------------------------------------
    def connect(self, link):
        """Follows a shared list from now on, or stops with an empty link."""
        with self.changing:
            link = (link or "").strip()
            if not link:
                self.remember(link=None, names=None, sheet=None, when=None, direct=None); return "The viewer no longer follows the shared list. The ships it had stay here."
            if shared.kind(link) == "app": raw, sheet = shared.ask(link)
            else: raw, sheet = shared.download(link), link
            if raw: self.install(raw, True, link=link, sheet=sheet, direct=True, when=time.time()); return self.said
            self.remember(link=link, sheet=sheet, direct=False, names=[], when=None)
            return "That sheet is private, so the viewer cannot read it by itself. Use “Download the latest”, then load the file."

    def refresh(self):
        with self.changing:
            link = self.settings.get("link")
            if not link: raise Problem("The viewer is not following a shared list.")
            if shared.kind(link) == "app": raw, sheet = shared.ask(link)
            else: raw, sheet = shared.download(link), link
            if not raw: self.remember(direct=False); raise Problem("The sheet is private, so the viewer cannot read it by itself. Use “Download the latest”, then load the file.")
            self.install(raw, True, sheet=sheet, direct=True, when=time.time())

    # ---- designs ---------------------------------------------------------------------
    def design(self, q):
        """A design worked out: statistics, price, and what sets it apart from the ship it is compared with."""
        b = self.book
        if not b.by_class: raise Problem(OLD)
        if q.get("copy") is not None:
            if q["copy"] not in b.ships: raise Problem("That ship is no longer in the list.")
            d = D.from_ship(b, q["copy"])
            if not D.is_design(b.ships[q["copy"]]): d["source"] = d["name"]; d["name"] = ""; d["notes"] = ""
            elif not d["source"]: d["source"] = ""
        else: d = D.clean(b, q.get("design"))
        s = D.row(b, d); base = q.get("base") if q.get("base") in b.ships else d["source"] or None; items = [dict(text=t if n == 1 else f"{n}x {t}", cost=round(c)) for t, n, c in D.lines(b, d).values()]
        return dict(design=d, ship=self.card(d["name"], s), items=items, hints=D.hints(b, d), base=base, was=self.card(base, b.ships[base]) if base else None, changes=D.changes(b, D.from_ship(b, base), d) if base else [], options=D.options(b, d["hull"]), mounts=D.mounts(b, d), next=self.next_points(d), paste=D.to_paste(self.raw(), s))

    def next_points(self, d):
        """What one more hardpoint of each size would cost, given those the design has."""
        now = D.extra_price(self.book, d["hull"], d["extra"], d["extras_in"]); add = lambda k: [n + (j == k) for j, n in enumerate(d["extra"])]
        return [] if sum(d["extra"]) >= sheets.MOST_EXTRA else [round(D.extra_price(self.book, d["hull"], add(k), d["extras_in"]) - now) for k in range(len(d["extra"]))]

    def save_design(self, q):
        """Adds a design to the list, or replaces the one it was opened from. Goes to the shared list when there is one."""
        with self.changing:
            b = self.book
            if not b.by_class: raise Problem(OLD)
            d = D.clean(b, q.get("design")); name = d["name"]
            if not 1 <= len(name) <= 60: raise Problem("Give the ship a name of up to 60 letters.")
            if name[0] in "=+-@'": raise Problem("Start the ship's name with a letter or a number.")
            old = next((n for n in b.ships if n.lower() == name.lower()), None)
            if old and old != q.get("replaces"): raise Problem(f"There is already a ship called {old}. Give this one another name.")
            if old and not D.is_design(b.ships[old]): raise Problem(f"{old} came with the list, so it stays as it is. Give your version another name.")
            if old and old != name: raise Problem(f"To change capital letters in {old}, delete it and save it again.")
            s = D.row(b, d); note = ""; link = self.settings.get("link")
            if link and shared.kind(link) == "app":
                try:
                    raw, sheet = shared.ask(link, dict(action="save", name=name, values=D.inputs(s), replace=name in self.settings.get("names", [])))
                    self.install(raw, True, sheet=sheet, when=time.time()); got = self.book.ships.get(name)
                    if not got: raise Problem("The shared list answered but the ship is not in it. Get the latest ships and look again.")
                    if num(got["Total price"]) != num(s["Total price"]): note = f"Saved. The shared sheet works its price out as ${num(got['Total price']):,}, not ${num(s['Total price']):,}, so its prices may have changed."
                    return note or f"{name} is in the shared list."
                except shared.Unreachable as e: note = f"{name} is saved on this computer only. {e} Save it again later to share it."
            self.keep_row(name, s)
            return note or (f"{name} is in your list." if not link else f"{name} is saved on this computer. To share it, paste its row into the Google Sheet.")

    def keep_row(self, name, s):
        raw = D.write(self.raw(), name, s); book = sheets.Book(io.BytesIO(raw)); got = book.ships.get(name)
        if s is None: right = got is None
        else: right = got is not None and all(got.get(k) == v or abs(num(got.get(k)) - num(v)) <= 1 for k, v in s.items() if v not in (None, "") and k in got)
        if not right: raise Problem("The spreadsheet did not take the change, so nothing was saved. Load a newer copy of it and try again.")
        self.keep(OWN, raw); self.book = book

    def delete_design(self, name):
        with self.changing:
            if name not in self.book.ships: return
            if not D.is_design(self.book.ships[name]): raise Problem("Only ships designed in the viewer can be deleted here.")
            link = self.settings.get("link")
            if name in self.settings.get("names", []) and link:
                if shared.kind(link) != "app": raise Problem("This ship is in the shared Google Sheet. Clear its row there, then get the latest ships.")
                raw, sheet = shared.ask(link, dict(action="delete", name=name)); self.install(raw, True, sheet=sheet, when=time.time())
            else: self.keep_row(name, None)

    # ---- setting up a battle ------------------------------------------------------
    def arrays(self, a, b, ask):
        """Engine arrays for two lists of ships as the page sends them."""
        S, W, names, guns, forced = [], [], [], [], {}; trying = bool(ask.get("trial")); book = trial.book(self.book) if trying else self.book
        for g, q in enumerate(a + b):
            side = int(g >= len(a)); name = q.get("ship")
            made = D.row(self.book, D.clean(self.book, q["design"])) if q.get("design") else None      # a design need not be saved to fight
            base = name
            if made: name = made["Ship"] or "New design"; base = next(iter(book.ships))
            elif name not in book.ships: raise Problem(f'There is no ship called "{name}" in the list.')
            elif trying and q.get("trial"): made = trial.fit(book, book.ships[name], q["trial"])
            crew = q.get("crew") or {}; change = {}
            def skill(who, key, extra=()):
                c = crew.get(key) or {}
                change[f"{who} bonus"] = whole(c.get("bonus"), -5, 20, f"{who} skill"); change[f"{who} level"] = whole(c.get("level"), 1, 4, f"{who} level")
                for field, column in extra: change[f"{who} {column}"] = whole(c.get(field), 0 if field == "rea" else -5, 40, f"{who} {column}")
            skill("Pilot", "pilot", [("rea", "REA")]); skill("Gunner", "gunner", [("rea", "REA"), ("init", "initiative")]); skill("Sensor Ops", "sensors", [("rea", "REA")])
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
            for key, column, top in (("posture", E.P_POST, 2), ("engineer", E.P_ENG, E.E_FLY2), ("gunnery", E.P_GUN, 1)):
                if o.get(key) not in (None, "", "auto"): f[column] = whole(o[key], 0, top, key.title())
            if not aboard: f[E.P_ENG] = E.E_NONE; f[E.P_FIX] = E.NEVER
            forced[g] = f; goal = GOALS.get(q.get("goal") or "cripple", E.CRIPPLE)
            count = whole(q.get("count", 1), 1, MAX_SHIPS, "The number of ships")
            again = sum((z.get("design") or {}).get("name") == name if z.get("design") else z.get("ship") == name for z in a + b) > 1
            for k in range(count):
                row, gs = book.ship(base, next(iter(book.crews)), side, g, goal, len(S), made, change)
                S.append(row); W += gs
                names.append(name + (f" {k + 1}" if count > 1 else "") + (f" ({'AB'[side]})" if again else ""))
            called = book.gun_names(base, made) * count; at = [int(x[E.W_BAT]) for x in W[len(W) - len(called):]]
            guns += [f"{n}, battery {k}" if len(set(at)) > 1 else n for n, k in zip(called, at)]
        if len(S) > MAX_SHIPS: raise Problem(f"A battle can have up to {MAX_SHIPS} ships.")
        for k in range(len(names)):                 # the same ship twice on one side still needs two names
            if names.count(names[k]) > 1:
                n = names[k]; same = [j for j in range(len(names)) if names[j] == n]
                for c, j in enumerate(same, 1): names[j] = f"{n} #{c}"
        G = self.book.settings()
        G[E.G_START] = whole(ask.get("start", 10), 0, 40, "Starting distance"); G[E.G_MAX] = whole(ask.get("max_rounds", 100), 1, 500, "The round limit")
        G[E.G_CHARGED] = int(bool(ask.get("charged")))
        if ask.get("converge") is not None:       # the page decides, whatever the spreadsheet's Rules tab says
            for setting in (E.G_LINE, E.G_TRACK): G[setting] = (G[setting] or 3) if ask["converge"] else 0
        if trying: trial.surprise(G, ask.get("surprise") or "ready"); trial.tweak(G, ask.get("tweaks") or [])
        return np.array(S, np.int64), np.array(W, np.int64).reshape(-1, len(E.MOUNT)), G, names, guns, forced

    def ask(self, q):
        """Checks a request, then queues it. Returns the job's number."""
        a, b = q.get("a") or [], q.get("b") or []; rows = None
        if q.get("mode") == "compare": a, b, rows, pairs = self.compare(q)
        if not a or not b: raise Problem("Pick at least one ship for each side.")
        n = whole(q.get("fights", 1), 1, MAX_FIGHTS, "The number of fights")
        seed = q.get("seed"); seed = random.randrange(1, 1_000_000) if seed in (None, "") else whole(seed, 0, 2_000_000_000, "The random seed")
        if not rows: pairs = [(a, [x]) for x in b] if q.get("mode") == "spread" else [(a, b)]
        ready = [self.arrays(x, y, q) for x, y in pairs]
        with self.lock:
            self.serial += 1; job = dict(id=self.serial, state="waiting", results=[], total=len(pairs), mode=q.get("mode"), fights=n, seed=seed, began=time.time(), error=None, rows=rows)
            self.jobs[self.serial] = job
            while len(self.jobs) > 20: old, _ = self.jobs.popitem(last=False); self.fights.pop(old, None)
            self.fights[job["id"]] = []
        self.todo.put((job, ready, [y for _, y in pairs], n, seed, bool(q.get("adaptive", True))))
        return job

    def compare(self, q):
        """A design and the ship it came from against the same opponents. Each row holds the numbers of its two battles."""
        if not self.book.by_class: raise Problem(OLD)
        crew = q.get("crew"); one = lambda **k: dict(dict(crew=crew, goal="cripple"), **k); base = q.get("base"); foes = q.get("against") or []
        if base is not None and base not in self.book.ships: raise Problem("Pick a ship to compare with.")
        if len(foes) > 20: raise Problem("Pick up to 20 opponents.")
        d = D.clean(self.book, q.get("design")); mine = [one(ship=d["name"], design=d)]; rows, pairs = [], []
        for foe in foes:
            them = [one(ship=foe.get("ship"), count=foe.get("count", 1))]; row = dict(foe=foe.get("name") or foe.get("ship"), before=None, even=False)
            if base and foe.get("ship") == base and foe.get("count", 1) == 1: row["even"] = True      # the original against itself wins half
            elif base: row["before"] = len(pairs); pairs.append(([one(ship=base)], them))
            row["after"] = len(pairs); pairs.append((mine, them)); rows.append(row)
        return mine, [f for _, f in pairs], rows, pairs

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
        none, a, b, ran, away, boarded, parted, both, gave_up = (int(x) for x in wins)
        ships = []
        for i in range(len(S)):
            o = out[i]; per = lambda x, y: float(x / y) if y else None
            ships.append(dict(name=names[i], side=int(S[i, E.SIDE]), dp=int(S[i, E.DP]), bp=int(S[i, E.BP]), field=int(S[i, E.FIELD]), start=int(G[E.G_START]) if S[i, E.SIDE] else 2 * int(G[E.G_START]) if G[E.G_FLANK] and i % 2 else 0,
                              survived=float(o[E.O_SURV] / n), escaped=float(o[E.O_ESC] / n), shots=float(o[E.O_SHOT] / n), hit=per(o[E.O_HIT], o[E.O_SHOT]), dealt=float(o[E.O_DEALT] / n),
                              taken=float(o[E.O_TAKEN] / n), range=per(o[E.O_RSUM], o[E.O_RN]), disrupted=per(o[E.O_DR], o[E.O_DN]), launched=float(o[E.O_LAUNCH] / n),
                              missile_hit=per(o[E.O_MHIT], o[E.O_LAUNCH]), ran=float(o[E.O_RAN] / n), near=float(o[E.O_NEAR] / n), fuel=float(o[E.O_FUEL] / n), burns=float(o[E.O_BURN] / n), pushed=float(o[E.O_PUSH] / n), dry=float(o[E.O_DRY] / n), nitro=float(o[E.O_NITRO] / n), flares=float(o[E.O_FLARE] / n), dark=float(o[E.O_DARK] / n), hides=bool(S[i, E.DARK]), wrecked=float(o[E.O_WRECK] / n), destroyed=float(o[E.O_BLOWN] / n), rams=float(o[E.O_RAM] / n), docked=float(o[E.O_DOCK] / n)))
        orders = [dict(ship=names[next(i for i in range(len(S)) if S[i, E.GROUP] == g)], side=k, text=T.advice(S, r["plans"][k], g, m.sits[k]).replace(", nothing, never stop to repair", ", no engineer").replace(", nothing", ", engineer only repairs")) for k in (0, 1) for g in m.side_groups[k]]
        return dict(a=a, b=b, none=none, ran=ran, away=away, boarded=boarded, parted=parted, both=both, gave_up=gave_up, n=n, rounds=float((length * np.arange(len(length))).sum() / n), median=half(.5), low=half(.1), high=half(.9),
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
            if self.path == "/api/sheet": self.app.load(raw); return self.send(200, dict(self.app.data(), note=self.app.said))
            if self.path == "/api/reset": self.app.reset(); return self.send(200, dict(self.app.data(), note=self.app.said))
            q = json.loads(raw or b"{}")
            if self.path == "/api/connect": note = self.app.connect(q.get("link")); return self.send(200, dict(self.app.data(), note=note))
            if self.path == "/api/refresh": self.app.refresh(); return self.send(200, dict(self.app.data(), note=self.app.said))
            if self.path == "/api/design": return self.send(200, self.app.design(q))
            if self.path == "/api/design/save": note = self.app.save_design(q); return self.send(200, dict(self.app.data(), note=note))
            if self.path == "/api/design/delete": self.app.delete_design(q.get("name")); return self.send(200, self.app.data())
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
