"""Reads the "Ships and Battle Setup" spreadsheet (an .xlsx download of the Google Sheet)."""
import re
import numpy as np
import openpyxl
import engine as E

EFFECTS = {n.lower(): k for k, n in enumerate(E.EFFECTS)}      # what the Effect column on the Weapons tab may say
SEARCH_DRONE = 2                                # added to every Sensor Ops roll
POST = {"offense": 0, "defense": 1, "balanced": 2}
ENG = {"none": 0, "boost": 1, "hard burn": 2, "flywheel": 3, "shields": 4, "weapons": 5, "flywheel 2": 6}
GOALS = {"cripple": E.CRIPPLE, "escape": E.ESCAPE, "board": E.BOARD, "cripple or run": E.CRIPPLE_OR_RUN}


CLASSES = ("Pinnace", "Sloop", "Clipper", "Galleon", "Cruiser", "Behemoth")      # what the Class columns may say, from small to large; blank is the first
LIGHT = "Light craft"                           # a class below the first, for hulls and weapons sorted by hardpoint size
SLOTS = range(1, 9)                             # the weapon columns a ship may have; most sheets stop at 4
RULES = {"The Position Line shrinks from round": ("G_LINE", 0), "It loses a space every (rounds)": ("G_LINE_EVERY", 0), "Until this many spaces are left": ("G_LINE_MIN", -1),
         "Shots get +1 to hit from round": ("G_TRACK", 0), "And +1 more every (rounds)": ("G_TRACK_EVERY", 0), "Up to": ("G_TRACK_MAX", 0),
         "Missile screen bonus": ("G_SCREEN", 0),
         "A ship is out once its disruption adds up to": ("G_FIGHT_ON", 0), "Fleets give up from this many ships": ("G_GIVE_UP", 0),
         "Burns of fuel a ship carries": ("G_FUEL", 0), "Hard Burns before only a desperate captain makes more": ("G_BURN_LIMIT", 0),
         "Captains may make Hard Burns to attack": ("G_ATTACK", 0)}      # the optional Rules tab: {rule: (setting, what to add)}. A blank leaves the engine's own value
SMALLER = (1, 2, 3)                             # how many sizes below the hull's own an extra hardpoint may be; most sheets have no such columns
SPLIT_DOWN = 2                                  # how many sizes below its hardpoint the guns of a split one are
MOST_EXTRA = 2                                  # extra hardpoints on one ship, whatever their size, on hulls whose hardpoints have sizes
BIG_CREW = 24                                  # with this many, a hit on the crew reaches only some of the decks
STATIONS = {"ship": 0, "station": 1, "large station": 2}       # what the Kind column on the Hulls tab may say
LANCE = "Laser Lance"; LANCE_BESIDE = 10300      # such a weapon needs a battery of its own, or the rest of $20,000 in the price
HARD_POINT = (6000, 1500)                       # a first extra hardpoint in battery 0 or 1; each more costs double the last
HARDPOINTS = {"Knife Laser": 0, "Spinal Rail Cannon": 2}       # every other weapon takes one


def table(ws, header_row):
    heads = {}
    names = []
    for c in ws[header_row]:
        h = str(c.value).strip() if c.value is not None else None
        if h in heads: heads[h] += 1; h = f"{h}#{heads[h]}"
        elif h: heads[h] = 1
        names.append(h)
    rows = []
    for r in ws.iter_rows(min_row=header_row + 1, values_only=True):
        if any(v not in (None, "") for v in r):
            rows.append({k: (None if v == "" else v) for k, v in zip(names, r) if k})
    return rows


def num(v, d=0):
    return d if v in (None, "") else int(round(float(str(v).replace(",", "").replace("$", ""))))


class Book:
    """Everything the simulator needs from the spreadsheet."""
    def __init__(self, path):
        wb = openpyxl.load_workbook(path, data_only=True)
        self.weapons = {r["Weapon"]: r for r in table(wb["Weapons"], 1) if r.get("Weapon")}
        self.ships = {r["Ship"]: r for r in table(wb["Ships"], 2) if r.get("Ship")}
        self.hulls = {r["Hull"]: r for r in table(wb["Hulls"], 1) if r.get("Hull")}
        self.crews = {r["Crew"]: r for r in table(wb["Crews"], 1) if r.get("Crew")}
        self.upgrades = {(r["Hull class"], r["Upgrade"], num(r["Level"])): r for r in table(wb["Upgrades"], 1) if r.get("Key")} if "Upgrades" in wb else {}      # what each upgrade costs and does on each class of hull
        gear = table(wb["Equipment"], 1) if "Equipment" in wb else []      # flat prices, on sheets from before the Upgrades tab
        self.armors = {r["Armor"]: (num(r["Price"]), num(r["DR"]), num(r["PEN Def"])) for r in gear if r.get("Armor")}
        self.shields = {r["Shield"]: (num(r["Price#2"]), num(r["Power Field"])) for r in gear if r.get("Shield")}
        self.ecm = {num(r["ECM level"]): num(r["Price#3"]) for r in gear if r.get("ECM level") is not None}
        self.jammer = {num(r["Jammer level"]): num(r["Price#5"]) for r in gear if r.get("Jammer level") is not None} or {0: 0}      # older sheets have none
        self.gear = {r["Other equipment"]: num(r["Price#4"]) for r in gear if r.get("Other equipment")}
        self.points = {num(r["Points added to one limit"]): num(r["Total price"]) for r in gear if r.get("Points added to one limit") is not None}
        self.plus_one = self.points.get(1, 0)
        self.hard_point = tuple(self.gear.get(f"Extra hardpoint, battery {k}", HARD_POINT[k]) for k in (0, 1))
        self.opponents = [r for r in table(wb["Standard Opponents"], 1) if r.get("Ship")] if "Standard Opponents" in wb else []
        for n, s in self.ships.items():
            if s.get("DP") is None:
                raise SystemExit(f'"{n}" has no calculated stats. Check its hull, armor and shield, then download the sheet again.')
        rules = {r["Rule"]: r["Value"] for r in table(wb["Rules"], 1) if r.get("Rule") and r.get("Value") not in (None, "")} if "Rules" in wb else {}
        self.rules = {n: v for n, v in rules.items() if n in RULES}
        self.by_class = bool(self.upgrades)
        self.outside = float(rules.get("Price of guns and extra hardpoints outside battery 1") or 1)      # the share of the price they cost
        b = wb["Battle"]
        self.setup = {b.cell(r, 1).value: b.cell(r, 3).value for r in range(4, 10)}
        self.roster = [r for r in table(b, 10) if r.get("In battle") == "Yes"]

    def settings(self):
        G = E.DEFAULT_SETTINGS.copy()
        G[E.G_START] = num(self.setup.get("Starting distance (ticks)"), 10)
        G[E.G_CHARGED] = int(self.setup.get("Slow weapons start charged") == "Yes")
        G[E.G_MAX] = num(self.setup.get("Stop after (rounds)"), 100)
        m, r = (self.weapons.get(n) for n in self.ammo({}))
        for w, i in ((m, E.G_MDMG), (r, E.G_RDMG)):
            if w: G[i] = num(w["Damage"])
        if m:
            G[E.G_MRANGE] = num(m["Max range (km)"]) // 1000; G[E.G_MSPEED] = num(m["Speed (ticks/round)"], 1)
            G[E.G_MPEN] = num(m["Penalty to be shot down"]); G[E.G_MMOD] = num(m.get("Damage modifier on impact"), G[E.G_MMOD])
            G[E.G_MFUEL] = num(m.get("Rounds of fuel"), 10)
            G[E.G_MBLAST] = num(m.get("Proximity damage"), G[E.G_MDMG] // 10); G[E.G_MTARGET] = num(m.get("Targeting score"), 4)
        if "Parasite" in self.weapons: G[E.G_PARASITE] = num(self.weapons["Parasite"].get("Intensity"), G[E.G_PARASITE])
        if r: G[E.G_RSPEED] = num(r.get("Speed (ticks/round)"), 1); G[E.G_RPEN] = num(r.get("Penalty to be shot down")); G[E.G_RBLAST] = num(r.get("Proximity damage"), G[E.G_RDMG] // 10)
        for rule, v in self.rules.items():
            setting, more = RULES[rule]; least = 0 if setting in ("G_LINE", "G_TRACK", "G_SCREEN", "G_FIGHT_ON", "G_GIVE_UP", "G_BURN_LIMIT", "G_ATTACK") else 1
            if num(v) + more < least: raise SystemExit(f'"{rule}" on the Rules tab must be {least - more} or more.')
            G[getattr(E, setting)] = num(v) + more
        return G

    def ship(self, name, crew, side, group, goal, index, change=None, crew_change=None):
        """One ship's row for the engine, and its guns. `change` overrides sheet columns."""
        if name not in self.ships: raise SystemExit(f'No ship called "{name}" on the Ships tab.')
        if crew not in self.crews: raise SystemExit(f'No crew called "{crew}" on the Crews tab.')
        s = dict(self.ships[name]); s.update(change or {}); c = dict(self.crews[crew]); c.update(crew_change or {})
        yes = lambda k: int(s.get(k) == "Yes"); flaw = s.get("Defects") or {}      # trial rules: the numbers of its defects, by engine column
        row = [side, group, num(s["DP"]), num(s["Buffer Points"]), num(s["Power Field"]), num(s["Armor DR"]), num(s["PEN Def"]),
               num(s["Move limit"]), num(s["Off limit"]), num(s["Def limit"]),
               num(c["Pilot bonus"]), num(c["Pilot level"]), num(c["Pilot REA"]), num(c["Engineer bonus"]), num(c["Engineer level"]),
               num(c["Sensor Ops bonus"]) + SEARCH_DRONE * yes("Search Drone") - num(flaw.get("old")), num(c["Sensor Ops level"]), num(s["Missiles carried"]), num(s["Rockets carried"]),
               yes("Shield Recharge"), yes("Sensor Suite"), yes("Flywheel"), yes("Capacitor"), num(s["Nitro charges"]),
               num(s["ECM level"]), goal, num(c.get("Assistant bonus")), num(c.get("Assistant level")),
               num(c.get("Captain bonus")), num(c.get("Captain level")), int(c.get("One-person") == "Yes"), num(s.get("Flares carried")),
               num(c.get("Sensor Ops REA"), 10), num(s.get("Jammer level")), yes("Stealth Hull"), num(s.get("Decoys carried")),
               yes("Computer Firewall"), yes("Anti-Grapple"), yes("EMP Shielding"), num(s.get("Parasites carried"))]
        hull = self.hulls.get(s.get("Hull"), {}); part = str(s.get("Exposed component") or hull.get("Exposed component") or "none").strip().lower()
        if part not in E.PARTS: raise SystemExit(f'"{part}" is not an exposed component the simulator knows. It knows {", ".join(E.PARTS)}.')
        kind = str(hull.get("Kind") or "Ship").strip().lower()
        row += [num(hull.get("Cargo (tons)")), int(num(hull.get("Full crew")) >= BIG_CREW), 2 * yes("Aggressive Grappler"), yes("Boarding Penetrator"), num(s.get("Marines")),
                2 * yes("Security System"), STATIONS.get(kind, 0), num(hull.get("Ticks from start"), 2), E.PARTS[part],
                num(hull.get("Component DP")), num(hull.get("Component DR")), num(hull.get("Component PEN Def")),
                num(s.get("Engine SP")) + num(flaw.get("thrust")), num(s.get("Missile Screen")), num(s.get("Extra fuel"))]
        row += [num(c["Pilot bonus"]) * yes("Fighter"), yes("Deep Stealth"), yes("Polymer shell"), yes("Data link"), yes("Defense radar"), yes("Fighter")] + [num(flaw.get(k)) for k in E.SHIP[E.LEAK:]]      # trial rules: no spreadsheet has these columns yet
        guns = []
        for k in SLOTS:
            w = s.get(f"Weapon {k}")
            if not w: continue
            sfx = "" if k == 1 else f"#{k}"
            guns += [self.gun(w, index, num(s.get("Battery" + sfx))) for _ in range(num(s.get("Qty" + sfx), 1))]
        for k, g in enumerate(guns):           # gunner 1 takes the first gun, and so on
            who = f"Gunner {k + 1}" if c.get(f"Gunner {k + 1} bonus") is not None else "Gunner"
            g += [num(c.get(f"{who} {what}"), num(c[f"Gunner {what}"])) for what in ("initiative", "REA", "bonus", "level")]
            w = self.weapons[self.gun_names(name, s)[k]]; effect = str(w.get("Effect") or "damage").strip().lower()
            para = self.weapons.get(self.ammo(w)[0].replace("Missile", "Parasite"), {}) if w["Kind"] == "Launcher" and not num(w.get("Missiles per launch")) else w
            if effect not in EFFECTS: raise SystemExit(f'"{w["Effect"]}" on the Weapons tab is not an effect the simulator knows. It knows {", ".join(EFFECTS)}.')
            g += [num(w.get("Shots per battle")), EFFECTS[effect], num(para.get("Intensity")), num(w.get("Max range (km)")) if effect != "damage" or w.get("Limited range") == "Yes" or num(w.get("Missiles per launch")) else 0,
                  num(w.get("Point defense bonus")), num(w.get("Extra field damage %")), num(w.get("Missiles per launch")), num(w.get("Speed (ticks/round)"), 1), num(w.get("Penalty to be shot down")), int(w.get("Torpedo") == "Yes")]
            g += [num(s.get("Spread fire %")) if w["Weapon"].startswith("Autocannon") else 0, int(w.get("Bloom") == "Yes"), num(w.get("Burn damage")), num(w.get("Bursts spread after (ticks)")), int(w.get("Depth charge") == "Yes"), *((num(w.get(k.title()), num(flaw.get(k))) if effect == "damage" else 0) for k in E.MOUNT[E.W_SEIZE:])]      # trial rules again
        return row, guns

    def gun(self, name, index, battery):
        if name not in self.weapons: raise SystemExit(f'No weapon called "{name}" on the Weapons tab.')
        w = self.weapons[name]
        if num(w.get("Missiles per launch")): return [index, num(w["Damage"]), 0, 1, 1000, 0, num(w.get("Rounds to recharge")), battery, 1, 0]      # it carries its own missiles
        if w["Kind"] == "Launcher": return [index, self.missile_size(w), 0, 1, 1000, 0, 0, battery, self.fires(w), 0]
        if w["Kind"] == "Ammo": raise SystemExit(f'{name} is ammunition. Fit a tube that fires it and set how many are carried.')
        return [index, num(w["Damage"]), int(w["Type"] == "PEN"), num(w["Shots per round"], 1), num(w["Km per -1 to hit"]),
                num(w["To-hit bonus"]), num(w.get("Rounds to recharge")), battery, 0,
                int(bool(re.search(r"laser|ion|plasma|rail cannon \(cap", name.lower())))]

    def hardening(self, hull):
        """What MIL Hardening costs: half the price of the hull."""
        return num(self.hulls[hull].get("Price")) // 2

    def problems(self, name, s=None):
        """What the rules would not allow about how a ship is fitted out."""
        s = s or self.ships[name]; hull = self.hulls.get(s["Hull"], {}); found = []
        slots = [(s.get(f"Weapon {k}"), "" if k == 1 else f"#{k}") for k in SLOTS]
        guns = [(w, num(s.get("Qty" + x), 1), num(s.get("Battery" + x))) for w, x in slots if w in self.weapons]
        extra = num(s.get("Extra hardpoints (battery 0)")) + num(s.get("Extra hardpoints (battery 1)"))
        have = num(hull.get("Hardpoints")) + extra
        each = [(b, q * num(self.weapons[w].get("Hardpoints"), HARDPOINTS.get(w, 1))) for w, q, b in guns]
        need = sum(n for _, n in each); front = sum(n for b, n in each if b == 0); front_room = have - num(s.get("Extra hardpoints (battery 1)"))
        smaller = {d: num(s.get(f"Extra hardpoints, {d} smaller")) for d in SMALLER}
        batteries = self.batteries(hull); at = num(s.get("Extras in battery"), 1); sizes = bool(batteries)
        if sizes:                              # one weapon to a hardpoint, of its size or smaller, or several split guns; and two alike can join, up to the hull's own class
            many = len(batteries) > 1; big = self.size(hull); fixed = [(w, q) for w, q, _ in guns if not num(self.weapons[w].get("Point defense bonus"))]
            turrets = sum(q for _, q, _ in guns) - sum(q for _, q in fixed)
            if not 1 <= at <= len(batteries): found.append(f"its extra hardpoints are in battery {at} and it has {len(batteries)}"); at = 1
            batteries[at - 1] = self.hardpoints({**hull, "Hardpoint sizes": "".join(f"{n}{chr(ord('A') + k + 1)}" for k, n in batteries[at - 1].items())}, extra, smaller)
            for b, room in enumerate(batteries, 1):
                mounted = []
                for w, q, c in guns:
                    row = self.weapons[w]; split = num(row.get("Guns per hardpoint"), 1)
                    if num(row.get("Point defense bonus")) or not num(row.get("Hardpoints"), 1) or (many and c != b): continue
                    mounted += [self.size(row) + self.down(row)] * -(-q // split) * num(row.get("Hardpoints"), 1)
                left = self.unmounted(mounted, room)
                if left: found.append(f"{left} of its {f'battery {b} ' if many else ''}weapons {'has' if left == 1 else 'have'} no hardpoint. Each takes one of its own size or larger, or two of the next size down joined")
            for w, _, b in guns:
                if many and not 1 <= b <= len(batteries) and not num(self.weapons[w].get("Point defense bonus")): found.append(f"the {w} must be in one of batteries 1 to {len(batteries)}")
            if not many and len({b for w, _, b in guns}) > 1: found.append("it has one battery, so all its weapons must be in the same one")
            if extra + sum(smaller.values()) > MOST_EXTRA: found.append(f"it has {extra + sum(smaller.values())} extra hardpoints and can have {MOST_EXTRA}")
            for d, n in smaller.items():
                if n and big - d < -1: found.append(f"there is no hardpoint {d} size{'s' if d > 1 else ''} smaller than its own")
            for w, _ in fixed:
                if self.size(self.weapons[w]) + self.down(self.weapons[w]) > big: found.append(f"the {w} is above its class, even with hardpoints joined")
            for w in dict.fromkeys(w for w, _ in fixed):
                many = sum(q for v, q in fixed if v == w)
                if many > 1 and not num(self.weapons[w].get("Hardpoints"), 1): found.append(f"it has {many} of the {w}, which takes no hardpoint and is limited to one")
            if turrets > num(hull.get("Point defense turrets")): found.append(f"it has {turrets} point defense turrets and can carry {num(hull.get('Point defense turrets'))}")
        elif hull and need > have: found.append(f"its weapons need {need} hardpoints and it has {have}")
        elif hull and front > front_room: found.append(f"its battery 0 weapons need {front} hardpoints and only {front_room} can be used for battery 0")
        for w, q, b in guns:
            if LANCE in w and any(b == c and v != w for v, _, c in guns) and not self.lance_paid(s):
                found.append(f"the {w} must have a battery of its own, unless its full price of ${num(self.weapons[w]['Price']) + self.lance_extra(w):,} is paid")
            if w.startswith("Station") and str(hull.get("Kind") or "Ship") == "Ship": found.append(f"only a space station can mount the {w}")
            if not sizes and self.size(self.weapons[w]) > self.size(hull): found.append(f"the {w} is too big for it. It can mount weapons up to {CLASSES[self.size(hull)]} class")
            if w.startswith("Spinal Rail Cannon") and s.get("Capacitor") != "Yes": found.append("the Spinal Rail Cannon needs a Capacitor Grid")
        if num(s.get("Flares carried")) and s.get("Flare Canister") != "Yes": found.append("it carries flares but has no Flare Canister")
        if num(s.get("Decoys carried")) and s.get("Flare Canister") != "Yes": found.append("it carries decoys but has no Flare Canister to launch them")
        if s.get("Shield Recharge") == "Yes" and not num(s.get("Power Field")): found.append("the Shield Recharge Module needs a shield generator")
        return found

    @staticmethod
    def size(row):
        """Where a weapon's or hull's class comes in CLASSES."""
        name = str(row.get("Class") or CLASSES[0]).strip().capitalize()
        if name == LIGHT: return -1
        if name not in CLASSES: raise SystemExit(f'"{row["Class"]}" is not a class the simulator knows. It knows {", ".join(CLASSES)}.')
        return CLASSES.index(name)

    @staticmethod
    def down(row):
        """How many sizes below its hardpoint a weapon is. Split guns are; several tubes that share a hardpoint are of its own size."""
        return SPLIT_DOWN if num(row.get("Guns per hardpoint")) > 1 and row["Kind"] != "Launcher" else 0

    @staticmethod
    def fires(tube):
        """What a tube fires, from its Fires column: siege missiles and parasites, rockets, or anything if it is blank."""
        kind = str(tube.get("Fires") or "").strip().lower()
        if kind not in ("", "missile", "rocket"): raise SystemExit(f'"{tube["Fires"]}" in the Fires column is not something a tube can fire. It can be Missile, Rocket or blank.')
        return {"missile": E.TUBE_SLOW, "rocket": E.TUBE_FAST}.get(kind, 1)

    @staticmethod
    def letter(size):
        """The letter for a size of hardpoint: A for light craft, B for a Pinnace, and so on."""
        return chr(ord("A") + size + 1)

    @staticmethod
    def unmounted(weapons, sizes):
        """How many weapons, given by size, are left over once the hardpoints are filled. The largest go first, each on a hardpoint of its own if there is one."""
        free = dict(sizes); left = 0

        def take(k, join=False):
            """Uses up a hardpoint of size k or, for a weapon, a larger one; failing that, two of the next size down."""
            for j in range(k, len(CLASSES)) if not join else (k,):
                if free.get(j, 0) > 0: free[j] -= 1; return True
            if k <= -1: return False
            was = dict(free)
            if take(k - 1, True) and take(k - 1, True): return True
            free.clear(); free.update(was); return False
        for k in sorted(weapons, reverse=True): left += not take(k)
        return left

    def batteries(self, hull):
        """The hardpoints of each of a hull's batteries, from text such as "3E / 4D". A hull without the "/" has one, and one whose hardpoints have no sizes has none."""
        return [z for t in str(hull.get("Hardpoint sizes") or "").split("/") if (z := self.hardpoints({**hull, "Hardpoint sizes": t}))]

    @staticmethod
    def hardpoints(hull, extra=0, smaller=None):
        """A hull's hardpoints by size, {class: how many}, from text such as "1C, 2B" where A is for light craft. Empty for a hull whose hardpoints have no sizes."""
        text = str(hull.get("Hardpoint sizes") or "").upper(); sizes = {}
        if re.sub(r"\d+\s*[A-G]|[\s,+/]", "", text): raise SystemExit(f'"{text}" is not a list of hardpoint sizes the simulator can read. Write it like "1C, 2B".')
        for n, letter in re.findall(r"(\d+)\s*([A-G])", text): k = ord(letter) - ord("A") - 1; sizes[k] = sizes.get(k, 0) + int(n)
        for d, n in {0: extra, **(smaller or {})}.items():
            if sizes and n: k = Book.size(hull) - d; sizes[k] = sizes.get(k, 0) + n
        return sizes

    def ammo(self, tube):
        """What a missile tube fires: the names of its missile and its rocket on the Weapons tab."""
        c = CLASSES[self.size(tube)]; z = "ABCDEFG"[self.size(tube) + 1]
        if f"Missile {z}" in self.weapons: return f"Missile {z}", f"Rocket {z}"      # a sheet whose weapons are sorted by hardpoint size
        return ("Missile", "Rocket") if c == CLASSES[0] else (f"{c} Torpedo", f"{c} Rocket")

    def missile_size(self, tube):
        """Damage of a tube's missiles as a percentage of a Pinnace's."""
        big = self.weapons.get(self.ammo(tube)[0]); small = self.weapons.get(self.ammo({})[0])
        return round(100 * num(big["Damage"]) / num(small["Damage"])) if big and small else 100

    def lance_extra(self, w):
        """The rest of the price of a Lance that fires with other guns: $10,300 on the first one's $9,700."""
        return round(num(self.weapons[w]["Price"]) * LANCE_BESIDE / 9700, -2)

    def lance_paid(self, s):
        return num(s.get("Other cost")) >= max((self.lance_extra(w) for k in SLOTS if LANCE in (w := s.get(f"Weapon {k}") or "") and w in self.weapons), default=0)

    def gun_names(self, ship, s=None):
        """The name of each gun on a ship, in the order `ship` lists them."""
        s = s or self.ships[ship]; slots = [(s.get(f"Weapon {k}"), "" if k == 1 else f"#{k}") for k in SLOTS]
        return [w for w, x in slots if w for _ in range(num(s.get("Qty" + x), 1))]

    def battle(self, roster=None):
        """Arrays for the ships on the Battle tab, plus names and any orders set by hand."""
        S, W, names, forced = [], [], [], {}
        roster = self.roster if roster is None else roster
        if {r.get("Side") for r in roster} != {"A", "B"}:
            raise SystemExit("Each ship in the battle needs side A or B, and both sides need a ship.")
        for g, r in enumerate(roster):
            f = {}
            if str(r.get("Range to hold (ticks)", "Auto")).lower() not in ("auto", "none"): f[E.P_RANGE] = num(r["Range to hold (ticks)"])
            if str(r.get("Posture", "Auto")).lower() in POST: f[E.P_POST] = POST[r["Posture"].lower()]
            if str(r.get("Engineer") or "Auto").lower() in ENG: f[E.P_ENG] = ENG[str(r["Engineer"]).lower()]
            forced[g] = f
            goal = GOALS[str(r.get("Goal") or "Cripple").lower()]
            many = num(r.get("How many"), 1)
            for k in range(many):
                row, guns = self.ship(r["Ship"], r.get("Crew") or "Standard", int(r["Side"] == "B"), g, goal, len(S), r.get("change"), r.get("crew_change"))
                S.append(row); W += guns
                names.append(r["Ship"] + (f" ({r['Side']})" if sum(q["Ship"] == r["Ship"] for q in roster) > 1 else "") + (f" {k + 1}" if many > 1 else ""))
        return np.array(S, np.int64), np.array(W, np.int64).reshape(-1, len(E.MOUNT)), names, forced
