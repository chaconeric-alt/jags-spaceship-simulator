"""Reads the "Ships and Battle Setup" spreadsheet (an .xlsx download of the Google Sheet)."""
import re
import numpy as np
import openpyxl
import engine as E

POST = {"offense": 0, "defense": 1, "balanced": 2}
ENG = {"none": 0, "boost": 1, "hard burn": 2, "flywheel": 3, "shields": 4, "weapons": 5}
GOALS = {"cripple": E.CRIPPLE, "escape": E.ESCAPE, "board": E.BOARD, "cripple or run": E.CRIPPLE_OR_RUN}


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
        self.crews = {r["Crew"]: r for r in table(wb["Crews"], 1) if r.get("Crew")}
        gear = table(wb["Equipment"], 1)
        self.armors = {r["Armor"]: (num(r["Price"]), num(r["DR"]), num(r["PEN Def"])) for r in gear if r.get("Armor")}
        self.shields = {r["Shield"]: (num(r["Price#2"]), num(r["Power Field"])) for r in gear if r.get("Shield")}
        self.ecm = {num(r["ECM level"]): num(r["Price#3"]) for r in gear if r.get("ECM level") is not None}
        self.gear = {r["Other equipment"]: num(r["Price#4"]) for r in gear if r.get("Other equipment")}
        self.plus_one = next(num(r["Total price"]) for r in gear if r.get("Points added to one limit") == 1)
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
               num(c["Sensor Ops bonus"]), num(c["Sensor Ops level"]), num(s["Missiles carried"]), num(s["Rockets carried"]),
               yes("Shield Recharge"), yes("Sensor Suite"), yes("Flywheel"), yes("Capacitor"), num(s["Nitro charges"]),
               num(s["ECM level"]), goal]
        guns = []
        for k in range(1, 5):
            w = s.get(f"Weapon {k}")
            if not w: continue
            sfx = "" if k == 1 else f"#{k}"
            guns += [self.gun(w, index, num(s.get("Battery" + sfx))) for _ in range(num(s.get("Qty" + sfx), 1))]
        for k, g in enumerate(guns):           # gunner 1 takes the first gun, and so on
            who = f"Gunner {k + 1}" if c.get(f"Gunner {k + 1} bonus") is not None else "Gunner"
            g += [num(c.get(f"{who} {what}"), num(c[f"Gunner {what}"])) for what in ("initiative", "REA", "bonus", "level")]
        return row, guns

    def gun(self, name, index, battery):
        if name not in self.weapons: raise SystemExit(f'No weapon called "{name}" on the Weapons tab.')
        w = self.weapons[name]
        if w["Kind"] == "Launcher": return [index, 0, 0, 1, 1000, 0, 0, battery, 1, 0]
        if w["Kind"] == "Ammo": raise SystemExit(f'{name} is ammunition. Fit a Missile Tube and set how many are carried.')
        return [index, num(w["Damage"]), int(w["Type"] == "PEN"), num(w["Shots per round"], 1), num(w["Km per -1 to hit"]),
                num(w["To-hit bonus"]), num(w.get("Rounds to recharge")), battery, 0,
                int(bool(re.search(r"laser|ion|plasma|rail cannon \(cap", name.lower())))]

    def gun_names(self, ship):
        """The name of each gun on a ship, in the order `ship` lists them."""
        s = self.ships[ship]; slots = [(s.get(f"Weapon {k}"), "" if k == 1 else f"#{k}") for k in range(1, 5)]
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
