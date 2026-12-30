"""Trial rules: proposed gear, weapons, crews, surprise and changed numbers, to try in the viewer before they are official.

Nothing here is in the spreadsheet or in the rules documents. The viewer uses it only while "Trial rules" is on, and works on a
copy of the ship list, so it goes with any ships spreadsheet and changes none. Prices are for a Pinnace; other classes pay in
proportion to what their stealth hull costs. docs/studies.md says what each rule does and how it tested.
"""
import copy
import design as D, engine as E, sheets
from design import Problem

num = sheets.num
BASE = "Autocannon"
STEALTH, SHELL, RADAR, TUBE, CHARGE = 500, 400, 300, 300, 30
CHARGES = 6                                        # depth charges in a tube
FIGHTER = "Trial fighter"

GEAR = (
    ("dark", "Deep Stealth", "Works on a stealth hull, which it includes if the ship has none. For 8 REA the sensor operator tries to go dark. The power field drops, and only an enemy sensor roll made by as much sees the ship. It cannot be used during a Hard Burn, or with an enemy within a tick. Firing gives the ship away for that round and the next. Two rounds unseen in a row is enough to get away."),
    ("shell", "Polymer shell", "Extra Buffer Points worth 30% of the ship's DP, and -1 to Move, Offense and Defense until they are used up."),
    ("radar", "Defense radar", "For 5 REA, adds the sensor operator's level to shots at missiles and fighters, for every friend in the same tick."),
    ("link", "Data link", "Free. The ship may hand its Sensor Suite or ECM result to a friend in the same tick, and goes without."),
    ("spread", "Spread fire", "Free, autocannons only. +3 to hit for 40% damage, with no aiming."),
    ("depth", "Depth charges", f"A tube of its own with {CHARGES} charges. Dropped where a hidden ship was last seen, up to 6 ticks away. They do no damage, but light up everything within a tick."),
)
WEAPONS = {   # key: name, copied from, price and damage as (part, whole) of the original, what else changes, what the page says
    "burst": ("Burst cannon", "Autocannon", (1800, 1500), (160, 270), {"Shots per round": 1, "Km per -1 to hit": 1000, "Bursts spread after (ticks)": 3},
              "One long-range shot a round at -1 for each 1,000 km, and another -4 for each tick past 3."),
    "bloom": ("Plasma bloom", "Autocannon", (1450, 1500), (2400, 270), {"Shots per round": 1, "Type": "IMP", "Rounds to recharge": 1, "Bloom": "Yes"},
              "Fills a tick up to 3 away and needs no roll to hit. Every ship there is hit, friends too, and each missile is destroyed on 1 or 2 on 1d6."),
    "strange": ("Strange matter torpedo", "Torpedo Tube", (2350, 2100), (1, 2), {}, "Half a torpedo's damage, and then a fire inside the ship until the engineer puts it out."),
    "grenade": ("Grenade launcher", "Mortar", (1, 2), (1, 2), {"Shots per battle": 6}, "A mortar with six shells of half the size, for half the price."),
}
BURN = (515, 2062)                                 # the fire a strange matter torpedo starts, as a part of a normal torpedo's damage
SURPRISE = (   # side B is the one surprised. The settings each step changes, and what the page says
    ("ready", "Both sides ready", {}, ""),
    ("surprised", "Surprised", {E.G_START: 4, E.G_COLD: 1}, "The fight starts at 4 ticks. Side B's guns and power fields are down in round 1."),
    ("major", "Major surprise", {E.G_START: 3, E.G_COLD: 1, E.G_FLANK: 1}, "The fight starts at 3 ticks, with every second ship of side A on the far side. Side B's guns and power fields are down in round 1."),
    ("critical", "Critical surprise", {E.G_START: 2, E.G_COLD: 2, E.G_GREEN: 1, E.G_FLANK: 1}, "The fight starts at 2 ticks, from both sides. Side B's guns and power fields are down for 2 rounds, and in round 1 it can neither boost nor dodge."),
    ("catastrophic", "Catastrophic surprise", {E.G_START: 1, E.G_COLD: 2, E.G_GREEN: 1, E.G_STUN: 1, E.G_FLANK: 1}, "The fight starts at 1 tick, from both sides. Side B's guns and power fields are down for 2 rounds, and in round 1 it cannot maneuver, boost or dodge."),
)

TWEAKS = (   # numbers of rules that already exist, each with a tick box of its own
    ("screen", "Weaker missile screens", {E.G_SCREEN: 0}, "A missile screen rolls at 10 instead of 14, less the missile's penalty to be shot down."),
    ("siege", "Siege missiles are harder to stop", {E.G_MPEN: -3}, "Siege missiles and parasites are at -3 to be shot down, by guns and by screens."),
)


def _crew(pilot, gunner, engineer, sensors, captain=(0, 0), first=None, alone=False):
    one = lambda q, **more: dict(bonus=q[0], level=q[1], rea=12, init=2, **more)
    return dict(pilot=dict(one(pilot), rea=15 if alone else 12), gunner=one(gunner), gunners=[one(first)] if first else [], engineer=one(engineer), sensors=one(sensors),
                captain=one(captain if captain[1] else (4, 0)), assistant=one((4, 0)), alone=alone)


CREWS = [dict(name="Trial: " + n, **c) for n, c in (
    ("Everyday", _crew((1, 2), (1, 2), (1, 2), (1, 2))), ("Standard", _crew((2, 2), (2, 2), (2, 2), (2, 2))),
    ("Raiders", _crew((3, 2), (3, 2), (2, 2), (2, 2), (4, 2), (4, 2))), ("Expert", _crew((3, 2), (4, 2), (3, 2), (3, 2), (4, 3), (4, 3))),
    ("Elite", _crew((5, 3), (5, 3), (5, 3), (5, 3), (5, 3))))]
PILOT = _crew((4, 2), (4, 2), (0, 0), (4, 2), alone=True)


def part(n, share): return round(n * share[0] / share[1])


def book(b):
    """A copy of the ship list with the trial weapons and the fighter in it. The original stays as it is."""
    t = copy.copy(b); t.weapons = dict(b.weapons); t.ships = dict(b.ships); t.hulls = dict(b.hulls)
    for name, like, price, damage, changes, _ in WEAPONS.values():
        for old, w in b.weapons.items():
            if not old.startswith(like + " ") or "(military)" in old: continue
            new = dict(w, Weapon=name + old[len(like):], Price=part(num(w["Price"]), price), Damage=part(num(w["Damage"]), damage), Notes="Trial rules", **changes)
            if name == "Strange matter torpedo": new["Burn damage"] = part(num(w["Damage"]), BURN)
            t.weapons[new["Weapon"]] = new
    for old, w in b.weapons.items():
        if old.startswith(("Missile Tube ", "Rocket Tube ")): t.weapons["Depth charges " + old[-1]] = dict(w, Weapon="Depth charges " + old[-1], Price=0, Fires=None, Notes="Trial rules", **{"Shots per battle": CHARGES, "Depth charge": "Yes"})
    if BASE + " A" in b.weapons:
        t.weapons["Fighter gun"] = dict(b.weapons[BASE + " A"], Weapon="Fighter gun", Damage=60, Price=0, Notes="Trial rules")
        t.hulls[FIGHTER] = {"Hull": FIGHTER, "Class": sheets.LIGHT, "Price": 2500, "DP": 300}
        t.ships[FIGHTER] = {"Ship": FIGHTER, "Hull": FIGHTER, "DP": 300, "Buffer Points": 0, "Power Field": 0, "Armor": "Light", "Armor DR": 10, "PEN Def": 24, "Move limit": 5, "Off limit": 4, "Def limit": 4, "Engine SP": 2, "Minor wound at": 100,
                            "Weapon 1": "Fighter gun", "Qty": 1, "Battery": 0, "Fighter": "Yes", "Total price": 2500, "Nitro charges": 0, "ECM level": 0, "Missiles carried": 0, "Rockets carried": 0,
                            "Notes": "Trial rules. One pilot, who starts each battle with a pool of Evasion points equal to their skill bonus and spends them to turn hits into misses. Three times its DP in one hit destroys it."}
    return t


def scale(t, ship):
    """What this ship pays for trial gear, as a share of what a Pinnace pays: the same steps as a stealth hull."""
    size = t.size(t.hulls.get(ship.get("Hull"), {})); row = t.upgrades.get((sheets.LIGHT if size < 0 else sheets.CLASSES[size], "Stealth Hull", 1)); small = t.upgrades.get((sheets.CLASSES[0], "Stealth Hull", 1))
    return num(row["Price"]) / num(small["Price"]) if row and small else 1


def stealth_hull(t):
    """What a Pinnace pays for a stealth hull."""
    row = t.upgrades.get((sheets.CLASSES[0], "Stealth Hull", 1)); return num(row["Price"]) if row else 1000


def gear_price(t, ship, key):
    p = {"dark": STEALTH + (0 if ship.get("Stealth Hull") == "Yes" else stealth_hull(t)), "shell": SHELL, "radar": RADAR, "depth": TUBE + CHARGES * CHARGE}.get(key, 0)
    return round(p * scale(t, ship))


def swapped(t, weapon, key):
    """The trial weapon that takes the place of this one, or None for a turret or a weapon with no counterpart its size."""
    w = t.weapons[weapon]
    if D.is_turret(t, weapon) or num(w.get("Hardpoints"), 1) != 1 or w["Kind"] == "Ammo" or w.get("Notes") == "Trial rules": return None
    new = f"{WEAPONS[key][0]} {t.letter(t.size(w))}"; split = " (split)" if num(w.get("Guns per hardpoint")) > 1 else ""
    return new + split if new + split in t.weapons else None if split else new if new in t.weapons else None


def slots(ship):
    return [(f"Weapon {k}", ship[f"Weapon {k}"], "Qty" + ("" if k == 1 else f"#{k}")) for k in sheets.SLOTS if ship.get(f"Weapon {k}")]


def gun_price(t, ship, key):
    """What changing a ship's guns adds to its price, or None if none of them can change."""
    more = [(num(t.weapons[new]["Price"]) - num(t.weapons[w]["Price"])) * num(ship.get(q), 1) for _, w, q in slots(ship) if w in t.weapons and (new := swapped(t, w, key))]
    return sum(more) if more else None


def fit(t, ship, want):
    """A copy of a ship with the trial gear and guns the page asked for."""
    if not isinstance(want, dict): raise Problem("The trial gear is not in the form the viewer expects.")
    s = dict(ship); gear = [k for k, _, _ in GEAR if (want.get("gear") or {}).get(k)]; key = want.get("guns") or ""; extra = sum(gear_price(t, ship, k) for k in gear)
    if ship.get("Fighter") == "Yes" and (gear or key): raise Problem("A fighter has no room for other trial gear.")
    if key:
        if key not in WEAPONS: raise Problem("That is not one of the trial weapons.")
        more = gun_price(t, ship, key)
        if more is None: raise Problem(f"{ship['Ship']} has no gun that a {WEAPONS[key][0].lower()} can replace.")
        extra += more
        for slot, w, _ in slots(ship): s[slot] = swapped(t, w, key) or w
    if "dark" in gear: s["Deep Stealth"] = s["Stealth Hull"] = "Yes"
    if "shell" in gear: s["Polymer shell"] = "Yes"; s["Buffer Points"] = num(s["Buffer Points"]) + num(s["DP"]) * 3 // 10
    if "radar" in gear: s["Defense radar"] = "Yes"
    if "link" in gear: s["Data link"] = "Yes"
    if "spread" in gear: s["Spread fire %"] = 40
    if "depth" in gear:
        free = next((k for k in sheets.SLOTS if not s.get(f"Weapon {k}")), None); tube = f"Depth charges {t.letter(t.size(t.hulls.get(s.get('Hull'), {})))}"
        if free is None or tube not in t.weapons: raise Problem(f"{ship['Ship']} has no room for a tube of depth charges.")
        x = "" if free == 1 else f"#{free}"; s[f"Weapon {free}"] = tube; s["Qty" + x] = 1; s["Battery" + x] = 0
    s["Total price"] = num(s["Total price"]) + extra
    return s


def surprise(G, key):
    """Changes the settings for how badly side B is surprised."""
    step = next((s for k, _, s, _ in SURPRISE if k == key), None)
    if step is None: raise Problem("That is not one of the kinds of surprise.")
    for k, v in step.items(): G[k] = v
    return G


def tweak(G, keys):
    """Changes the settings for the rules the page has ticked."""
    known = {k: s for k, _, s, _ in TWEAKS}
    if not isinstance(keys, list) or any(not isinstance(k, str) or k not in known for k in keys): raise Problem("That is not one of the trial rules.")
    for key in keys:
        for k, v in known[key].items(): G[k] = v
    return G


def offer(t, card):
    """What the page needs to know. `card` makes the page's description of a ship."""
    prices = {n: dict(gear={k: gear_price(t, s, k) for k, _, _ in GEAR}, guns={k: p for k in WEAPONS if (p := gun_price(t, s, k)) is not None}) for n, s in t.ships.items() if s.get("Fighter") != "Yes"}
    for n, s in t.ships.items():              # spread fire is for autocannons only
        if n in prices and not any(w.startswith(BASE) for _, w, _ in slots(s)): del prices[n]["gear"]["spread"]
    return dict(gear=[dict(key=k, name=n, about=a) for k, n, a in GEAR], guns=[dict(key=k, name=v[0], about=v[5]) for k, v in WEAPONS.items()],
                surprise=[dict(key=k, name=n, about=a) for k, n, _, a in SURPRISE], tweaks=[dict(key=k, name=n, about=a) for k, n, _, a in TWEAKS], crews=CREWS, prices=prices,
                fighter=dict(card(FIGHTER, t.ships[FIGHTER]), crew=PILOT) if FIGHTER in t.ships else None)
