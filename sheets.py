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
        gear = table(wb["Equipment"], 1)
        self.armors = {r["Armor"]: (num(r["Price"]), num(r["DR"]), num(r["PEN Def"])) for r in gear if r.get("Armor")}
        self.shields = {r["Shield"]: (num(r["Price#2"]), num(r["Power Field"])) for r in gear if r.get("Shield")}
        self.ecm = {num(r["ECM level"]): num(r["Price#3"]) for r in gear if r.get("ECM level") is not None}
        self.jammer = {num(r["Jammer level"]): num(r["Price#5"]) for r in gear if r.get("Jammer level") is not None} or {0: 0}      # older sheets have none
        self.gear = {r["Other equipment"]: num(r["Price#4"]) for r in gear if r.get("Other equipment")}
        self.points = {num(r["Points added to one limit"]): num(r["Total price"]) for r in gear if r.get("Points added to one limit") is not None}
        self.plus_one = self.points[1]
        self.hard_point = tuple(self.gear.get(f"Extra hardpoint, battery {k}", HARD_POINT[k]) for k in (0, 1))
        self.opponents = [r for r in table(wb["Standard Opponents"], 1) if r.get("Ship")] if "Standard Opponents" in wb else []
        for n, s in self.ships.items():
            if s.get("DP") is None:
                raise SystemExit(f'"{n}" has no calculated stats. Check its hull, armor and shield, then download the sheet again.')
        b = wb["Battle"]
        self.setup = {b.cell(r, 1).value: b.cell(r, 3).value for r in range(4, 10)}
        self.roster = [r for r in table(b, 10) if r.get("In battle") == "Yes"]

    def settings(self):
        G = E.DEFAULT_SETTINGS.copy()
        G[E.G_START] = num(self.setup.get("Starting distance (ticks)"), 10)
        G[E.G_CHARGED] = int(self.setup.get("Slow weapons start charged") == "Yes")
        G[E.G_MAX] = num(self.setup.get("Stop after (rounds)"), 100)
        for name, i in (("Missile", E.G_MDMG), ("Rocket", E.G_RDMG)):
            if name in self.weapons: G[i] = num(self.weapons[name]["Damage"])
        m = self.weapons.get("Missile")
        if m:
            G[E.G_MRANGE] = num(m["Max range (km)"]) // 1000; G[E.G_MSPEED] = num(m["Speed (ticks/round)"], 1)
            G[E.G_MPEN] = num(m["Penalty to be shot down"]); G[E.G_MMOD] = num(m["Damage modifier on impact"])
            G[E.G_MFUEL] = num(m["Rounds of fuel"], 10)
            G[E.G_MBLAST] = num(m.get("Proximity damage"), G[E.G_MDMG] // 10); G[E.G_MTARGET] = num(m.get("Targeting score"), 4)
        if "Parasite" in self.weapons: G[E.G_PARASITE] = num(self.weapons["Parasite"].get("Intensity"), G[E.G_PARASITE])
        r = self.weapons.get("Rocket")
        if r: G[E.G_RBLAST] = num(r.get("Proximity damage"), G[E.G_RDMG] // 10)
        return G

    def ship(self, name, crew, side, group, goal, index, change=None, crew_change=None):
        """One ship's row for the engine, and its guns. `change` overrides sheet columns."""
        if name not in self.ships: raise SystemExit(f'No ship called "{name}" on the Ships tab.')
        if crew not in self.crews: raise SystemExit(f'No crew called "{crew}" on the Crews tab.')
        s = dict(self.ships[name]); s.update(change or {}); c = dict(self.crews[crew]); c.update(crew_change or {})
        yes = lambda k: int(s.get(k) == "Yes")
        row = [side, group, num(s["DP"]), num(s["Buffer Points"]), num(s["Power Field"]), num(s["Armor DR"]), num(s["PEN Def"]),
               num(s["Move limit"]), num(s["Off limit"]), num(s["Def limit"]),
               num(c["Pilot bonus"]), num(c["Pilot level"]), num(c["Pilot REA"]), num(c["Engineer bonus"]), num(c["Engineer level"]),
               num(c["Sensor Ops bonus"]) + SEARCH_DRONE * yes("Search Drone"), num(c["Sensor Ops level"]), num(s["Missiles carried"]), num(s["Rockets carried"]),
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
                num(hull.get("Component DP")), num(hull.get("Component DR")), num(hull.get("Component PEN Def"))]
        guns = []
        for k in range(1, 5):
            w = s.get(f"Weapon {k}")
            if not w: continue
            sfx = "" if k == 1 else f"#{k}"
            guns += [self.gun(w, index, num(s.get("Battery" + sfx))) for _ in range(num(s.get("Qty" + sfx), 1))]
        for k, g in enumerate(guns):           # gunner 1 takes the first gun, and so on
            who = f"Gunner {k + 1}" if c.get(f"Gunner {k + 1} bonus") is not None else "Gunner"
            g += [num(c.get(f"{who} {what}"), num(c[f"Gunner {what}"])) for what in ("initiative", "REA", "bonus", "level")]
            w = self.weapons[self.gun_names(name, s)[k]]; effect = str(w.get("Effect") or "damage").strip().lower()
            if effect not in EFFECTS: raise SystemExit(f'"{w["Effect"]}" on the Weapons tab is not an effect the simulator knows. It knows {", ".join(EFFECTS)}.')
            g += [num(w.get("Shots per battle")), EFFECTS[effect], num(w.get("Intensity")), num(w.get("Max range (km)")) if effect != "damage" else 0]
        return row, guns

    def gun(self, name, index, battery):
        if name not in self.weapons: raise SystemExit(f'No weapon called "{name}" on the Weapons tab.')
        w = self.weapons[name]
        if w["Kind"] == "Launcher": return [index, self.missile_size(w), 0, 1, 1000, 0, 0, battery, 1, 0]
        if w["Kind"] == "Ammo": raise SystemExit(f'{name} is ammunition. Fit a Missile Tube and set how many are carried.')
        return [index, num(w["Damage"]), int(w["Type"] == "PEN"), num(w["Shots per round"], 1), num(w["Km per -1 to hit"]),
                num(w["To-hit bonus"]), num(w.get("Rounds to recharge")), battery, 0,
                int(bool(re.search(r"laser|ion|plasma|rail cannon \(cap", name.lower())))]

    def hardening(self, hull):
        """What MIL Hardening costs: half the price of the hull."""
        return num(self.hulls[hull].get("Price")) // 2

    def problems(self, name, s=None):
        """What the rules would not allow about how a ship is fitted out."""
        s = s or self.ships[name]; hull = self.hulls.get(s["Hull"], {}); found = []
        slots = [(s.get(f"Weapon {k}"), "" if k == 1 else f"#{k}") for k in range(1, 5)]
        guns = [(w, num(s.get("Qty" + x), 1), num(s.get("Battery" + x))) for w, x in slots if w in self.weapons]
        extra = num(s.get("Extra hardpoints (battery 0)")) + num(s.get("Extra hardpoints (battery 1)"))
        have = num(hull.get("Hardpoints")) + extra
        each = [(b, q * num(self.weapons[w].get("Hardpoints"), HARDPOINTS.get(w, 1))) for w, q, b in guns]
        need = sum(n for _, n in each); front = sum(n for b, n in each if b == 0); room = have - num(s.get("Extra hardpoints (battery 1)"))
        if hull and need > have: found.append(f"its weapons need {need} hardpoints and it has {have}")
        elif hull and front > room: found.append(f"its battery 0 weapons need {front} hardpoints and only {room} can be used for battery 0")
        for w, q, b in guns:
            if LANCE in w and any(b == c and v != w for v, _, c in guns) and not self.lance_paid(s):
                found.append(f"the {w} must have a battery of its own, unless its full price of ${num(self.weapons[w]['Price']) + self.lance_extra(w):,} is paid")
            if w.startswith("Station") and str(hull.get("Kind") or "Ship") == "Ship": found.append(f"only a space station can mount the {w}")
            if self.size(self.weapons[w]) > self.size(hull): found.append(f"the {w} is too big for it. It can mount weapons up to {CLASSES[self.size(hull)]} class")
            if w == "Spinal Rail Cannon" and s.get("Capacitor") != "Yes": found.append("the Spinal Rail Cannon needs a Capacitor Grid")
        if num(s.get("Flares carried")) and s.get("Flare Canister") != "Yes": found.append("it carries flares but has no Flare Canister")
        if num(s.get("Decoys carried")) and s.get("Flare Canister") != "Yes": found.append("it carries decoys but has no Flare Canister to launch them")
        if s.get("Shield Recharge") == "Yes" and not num(s.get("Power Field")): found.append("the Shield Recharge Module needs a shield generator")
        return found

    @staticmethod
    def size(row):
        """Where a weapon's or hull's class comes in CLASSES."""
        name = str(row.get("Class") or CLASSES[0]).strip().capitalize()
        if name not in CLASSES: raise SystemExit(f'"{row["Class"]}" is not a class the simulator knows. It knows {", ".join(CLASSES)}.')
        return CLASSES.index(name)

    def ammo(self, tube):
        """What a missile tube fires: the names of its missile and its rocket on the Weapons tab."""
        c = CLASSES[self.size(tube)]
        return ("Missile", "Rocket") if c == CLASSES[0] else (f"{c} Torpedo", f"{c} Rocket")

    def missile_size(self, tube):
        """Damage of a tube's missiles as a percentage of a Pinnace's."""
        big = self.weapons.get(self.ammo(tube)[0]); small = self.weapons.get("Missile")
        return round(100 * num(big["Damage"]) / num(small["Damage"])) if big and small else 100

    def lance_extra(self, w):
        """The rest of the price of a Lance that fires with other guns: $10,300 on the first one's $9,700."""
        return round(num(self.weapons[w]["Price"]) * LANCE_BESIDE / 9700, -2)

    def lance_paid(self, s):
        return num(s.get("Other cost")) >= max((self.lance_extra(w) for k in range(1, 5) if LANCE in (w := s.get(f"Weapon {k}") or "") and w in self.weapons), default=0)

    def gun_names(self, ship, s=None):
        """The name of each gun on a ship, in the order `ship` lists them."""
        s = s or self.ships[ship]; slots = [(s.get(f"Weapon {k}"), "" if k == 1 else f"#{k}") for k in range(1, 5)]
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
