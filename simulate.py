"""JAGS spaceship combat simulator.

  python simulate.py battle  "Ships and Battle Setup.xlsx"    fight the battle on the Battle tab
  python simulate.py watch   "Ships and Battle Setup.xlsx"    describe one of those fights in words
  python simulate.py price   "Ships and Battle Setup.xlsx"    price weapons and equipment by win chance
  python simulate.py rivals  "Ships and Battle Setup.xlsx"    run --ship against every standard opponent
  python simulate.py checks  "Ships and Battle Setup.xlsx"    mirror matches, crew skill, engineering, sensors, missiles, running

The spreadsheet is the Google Sheet saved with File > Download > Microsoft Excel (.xlsx).
Results are added to .csv files in the results folder, in the same columns as the Battle Results sheet.
"""
import argparse, csv, datetime, os, time
import numpy as np
import design as D, engine as E, sheets, story, tactics as T

HERE = os.path.dirname(os.path.abspath(__file__))
BATTLES = ["Battle ID", "Run at", "Battle name", "Side A", "Side B", "Side A price", "Side B price", "Fights",
           "Side A wins", "Side B wins", "Escapes", "No result", "Side A win %", "Side B win %", "Margin of error",
           "Average rounds", "Side A DP lost %", "Side B DP lost %", "Starting distance", "Seed", "Simulator version", "Notes",
           "Draw %", "Median rounds", "Middle 80% of fights", "Reached boarding range %", "How fights ended"]
BURNS = ["Hard Burns", "Went past the Hard Burn limit %", "Ended with no fuel %"]
CONTACT = ["Blew up %", "System Failure rolls", "Fires", "Rams", "Grapples that held"]
SHIPS = ["Battle ID", "Side", "Ship", "How many", "Setup", "Crew", "Range held", "Posture", "Engineer", "Survived %",
         "Shots fired", "Hit %", "Damage dealt", "Damage taken", "Average range", "First disrupted",
         "Missiles fired", "Missile hit %", "Broke off %", "Fuel burns", "Rockets fired", "Flares used", "Nitro used", "Decoys used", "Resisted attacks that took hold", *CONTACT, *BURNS]


def save(name, head, rows):
    folder = os.path.join(HERE, "results"); os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name); new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new: w.writerow(head)
        w.writerows(rows)
    return path


def lasted(r, share):
    """The round by which this share of the fights had ended."""
    return int(np.searchsorted(np.cumsum(r["length"]), share * r["n"]))


def used_up(S, r):
    """What each side spends in a fight: nitro, missiles, rockets, flares, and the share of its DP lost."""
    row = []
    for k in (0, 1):
        o = r["out"][S[:, E.SIDE] == k].sum(0) / r["n"]
        row += [round(float(x), 2) for x in (o[E.O_NITRO], o[E.O_LAUNCH] - o[E.O_ROCKET], o[E.O_ROCKET], o[E.O_FLARE])]
        row.append(round(float(o[E.O_TAKEN] / S[S[:, E.SIDE] == k, E.DP].sum()), 3))
    return row


def contact(o, n):
    return [round(float(o[E.O_BLOWN] / n), 4)] + [round(float(o[c] / n), 2) for c in (E.O_GAMBLE, E.O_FIRE, E.O_RAM, E.O_DOCK)]


def burned(o, n): return [round(float(o[E.O_BURN] / n), 2), round(float(o[E.O_PUSH] / n), 3), round(float(o[E.O_DRY] / n), 3)]


def ended(r):
    """How the fights ended, in words."""
    none, a, b, ran, away, boarded, parted, both, gave_up = (int(x) for x in r["wins"])
    kinds = (("crippled", a + b - away - boarded - gave_up), ("escaped", away), ("boarded", boarded), ("gave up", gave_up), ("broke off", ran - parted),
             ("parted by agreement", parted), ("both knocked out", both), ("out of time", none - both))
    return ", ".join(f"{name} {x / r['n']:.1%}" for name, x in kinds if x)


def setup_text(s):
    guns = [f"{sheets.num(s.get('Qty' + x), 1)}x {s[f'Weapon {k}']}" for k, x in ((1, ""), (2, "#2"), (3, "#3"), (4, "#4")) if s.get(f"Weapon {k}")]
    extra = [k for k in ("MIL Hardening", "Shield Recharge", "Sensor Suite", "Flywheel", "Capacitor", "Stealth Hull", "Search Drone", "Computer Firewall", "Anti-Grapple", "EMP Shielding", "Aggressive Grappler", "Boarding Penetrator", "Security System") if s.get(k) == "Yes"]
    extra += [f"{k} {sheets.num(s[k]):+d}" for k in ("Move +", "Off +", "Def +") if sheets.num(s.get(k))]
    extra += [f"{sheets.num(s[k])} {k.lower()}" for k in ("Missiles carried", "Rockets carried", "Nitro charges", "Extra fuel", "Decoys carried", "Parasites carried", "Marines") if sheets.num(s.get(k))]
    if sheets.num(s.get("ECM level")): extra.append(f"ECM {sheets.num(s['ECM level'])}")
    if sheets.num(s.get("Jammer level")): extra.append(f"Jammer {sheets.num(s['Jammer level'])}")
    armor = f"{s['Armor']} armor" + (f", {s['Shield']} shield" if s.get("Shield") not in (None, "None") else "")
    return "; ".join([s["Hull"], armor] + guns + extra)


def settings_of(book, args):
    n = args.fights or sheets.num(book.setup.get("Fights to run"), 10000)
    seed = args.seed or sheets.num(book.setup.get("Random seed (blank for a new one)")) or int(time.time()) % 1_000_000
    return n, seed


def battle(book, args, roster=None, name=None, notes=""):
    n, seed = settings_of(book, args)
    roster = book.roster if roster is None else roster
    S, W, names, forced = book.battle(roster)
    m = T.Match(S, W, book.settings(), forced, seed)
    r = m.solve(adaptive=not args.fixed, final=n)
    none, a, b, ran, esc = (int(x) for x in r["wins"][:5])
    now = datetime.datetime.now(); bid = now.strftime("%Y%m%d-%H%M%S")
    side = lambda k: ", ".join(f"{sheets.num(q.get('How many'), 1)}x {q['Ship']}" for q in roster if q["Side"] == k)
    price = lambda k: sum(sheets.num(q.get("How many"), 1) * sheets.num(book.ships[q["Ship"]]["Total price"]) for q in roster if q["Side"] == k)
    lost = [float(np.mean([min(1, r["out"][i, E.O_TAKEN] / n / S[i, E.DP]) for i in range(len(S)) if S[i, E.SIDE] == k])) for k in (0, 1)]
    moe = 1.96 * (a / n * (1 - a / n) / n) ** 0.5
    words = [[f"{q['Ship']}: " + T.advice(S, r["plans"][k], g, m.sits[k]) for g, q in enumerate(roster) if q["Side"] == "AB"[k]] for k in (0, 1)]
    text = " | ".join(words[0] + words[1])
    text += f" | A better plan might still add up to {100 * max(r['gain']):.1f} points."
    row = [bid, now.strftime("%Y-%m-%d %H:%M"), name or book.setup.get("Battle name") or "", side("A"), side("B"), price("A"), price("B"), n,
           a, b, esc + ran, none, a / n, b / n, round(moe, 4), round(r["rounds"], 1), round(lost[0], 3), round(lost[1], 3),
           int(m.G[E.G_START]), seed, E.VERSION, (notes + " " + text).strip(),
           (none + ran) / n, lasted(r, .5), f"{lasted(r, .1)} to {lasted(r, .9)}", round(max(r["out"][:, E.O_NEAR]) / n, 3), ended(r)]
    ship_rows = []
    for g, q in enumerate(roster):
        idx = [i for i in range(len(S)) if S[i, E.GROUP] == g]; k = int(S[idx[0], E.SIDE])
        o = r["out"][idx].sum(0); c = len(idx); p = r["main"][k][g, m.sits[k]]
        some = lambda col, f: f(p[0, col]) if len(set(p[:, col].tolist())) == 1 else "Varies: " + "/".join(str(f(v)) for v in p[:, col])
        ship_rows.append([bid, "AB"[k], q["Ship"], c, setup_text(book.ships[q["Ship"]]), q.get("Crew") or "Standard",
                          some(E.P_RANGE, int), some(E.P_POST, lambda v: T.POSTURE[v].title()), some(E.P_ENG, lambda v: T.ENGINEER[v].title()),
                          round(o[E.O_SURV] / n / c, 4), round(o[E.O_SHOT] / n / c, 2), round(o[E.O_HIT] / max(1, o[E.O_SHOT]), 4),
                          round(o[E.O_DEALT] / n / c), round(o[E.O_TAKEN] / n / c), round(o[E.O_RSUM] / max(1, o[E.O_RN]), 1),
                          round(o[E.O_DR] / o[E.O_DN], 1) if o[E.O_DN] else "",
                          round(o[E.O_LAUNCH] / n / c, 2), round(o[E.O_MHIT] / o[E.O_LAUNCH], 3) if o[E.O_LAUNCH] else "", round(o[E.O_RAN] / n / c, 3), round(o[E.O_FUEL] / n / c, 2),
                          round(o[E.O_ROCKET] / n / c, 2), round(o[E.O_FLARE] / n / c, 2), round(o[E.O_NITRO] / n / c, 2), round(o[E.O_DECOY] / n / c, 2), round(o[E.O_AFFECT] / n / c, 2),
                          *contact(o, n * c), *burned(o, n * c)])
    print(f"\n{side('A')}  v  {side('B')}   ({n:,} fights, seed {seed})")
    print(f"  Side A wins {a / n:.1%}, side B wins {b / n:.1%}, draw {(none + ran) / n:.1%}; give or take {moe:.1%}")
    print(f"  Half the fights end by round {lasted(r, .5)}, and the middle 80% last {lasted(r, .1)} to {lasted(r, .9)} rounds")
    for k in (0, 1):
        for w in words[k]: print(f"  {'AB'[k]}  " + w.replace("; ", "\n       "))
    print(f"  A better plan might still gain side A {r['gain'][0]:.1%} and side B {r['gain'][1]:.1%}.")
    p1 = save("battles.csv", BATTLES, [row]); save("ship_results.csv", SHIPS, ship_rows)
    print("  Saved to", os.path.dirname(p1))
    return row, ship_rows


def watch(book, args):
    _, seed = settings_of(book, args)
    S, W, names, forced = book.battle()
    m = T.Match(S, W, book.settings(), forced, seed)
    r = m.solve(adaptive=not args.fixed, final=100)
    guns = [g for q in book.roster for _ in range(sheets.num(q.get("How many"), 1)) for g in book.gun_names(q["Ship"])]
    print(story.as_text(story.Story(S, W, m.G, names, guns).tell(seed, m.merge(*r["main"]))))


PER_POINT = 120       # the price target: $1,200 for each 10 points of win chance on a $12,000 Pinnace


def guideline(ship_price, now, old, qty, pts):
    """The price guideline: spending 10% of a ship's price on combat should win about 10% more fights,
    and twice the price should win nearly always. Returns extra cost %, price that fits, verdict."""
    extra = 100 * (now - old) * qty / ship_price
    fits = old + pts / 100 * ship_price / qty if abs(pts) >= 1 else old
    expect = max(-48, min(48, extra))             # nobody can gain more than 50 points on an even fight
    verdict = "Near win limit" if pts > 40 and extra > 40 else "Fits" if abs(pts - expect) <= 7.5 else "Underpriced" if pts > expect else "Overpriced"
    return round(extra, 1), round(fits, -2), verdict


def suggest(price, old, qty, pts, per=PER_POINT):
    """A price at the target rate, and whether to change the one it has. Points under 1 are search noise.
    Past 40 points the fight is nearly always won, so the price is only a minimum."""
    fits = round(old + pts * per / qty, -2) if abs(pts) >= 1 else old
    return fits, "At least this" if pts > 40 else "Keep" if abs(price - fits) <= max(2.5 * per, .15 * abs(price)) else "Raise" if fits > price else "Lower"


def candidates(book, base):
    """(what changes, price asked, price already in the stock ship, how many, sheet columns to change)"""
    if book.by_class: yield from upgrades(book, base); return
    s = book.ships[base]; stock = s["Weapon 1"]; qty = sheets.num(s["Qty"], 1)
    old = sheets.num(book.weapons[stock]["Price"]); size = book.size(book.weapons[stock])
    for w, r in book.weapons.items():
        if r["Kind"] != "Gun" or r.get("Effect") or w == stock or w.startswith(("Spinal", "Station")) or "prototype" in w or book.size(r) != size: continue
        now = sheets.num(r["Price"]) + (book.lance_extra(w) if sheets.LANCE in w else 0)      # costs more beside other guns than in a battery of its own
        yield f"1x {w}", now, old, 1, {"Qty": qty - 1, "Weapon 2": w, "Qty#2": 1, "Battery#2": 0}
        yield f"{qty}x {w}", now, old, qty, {"Weapon 1": w}
    for n, (p, dr, pen) in book.armors.items():
        if n != s["Armor"]: yield f"{n} armor", p, 0, 1, {"Armor DR": dr, "PEN Def": pen}
    for n, (p, f) in book.shields.items():
        if f: yield f"{n} shield", p, 0, 1, {"Power Field": f}
    n, (p, f) = next((n, v) for n, v in book.shields.items() if v[1])
    g = book.gear
    yield f"{n} with recharge", p + g["Shield Recharge Module"], 0, 1, {"Power Field": f, "Shield Recharge": "Yes"}
    yield "MIL Hardening (20% of DP)", book.hardening(s["Hull"]), 0, 1, {"Buffer Points": sheets.num(s["DP"]) // 5}
    for c, n in (("Move limit", "Move +1"), ("Off limit", "Offense +1"), ("Def limit", "Defense +1")):
        yield n, book.plus_one, 0, 1, {c: sheets.num(s[c]) + 1}
    yield "Sensor Suite", g["Sensor Suite"], 0, 1, {"Sensor Suite": "Yes"}
    rig = g["Nitro charge"]                     # the rig costs as much as a charge
    for k in (1, 2, 4): yield f"Nitro Rig and {k} charge{'s' if k > 1 else ''}", rig + k * rig, 0, 1, {"Nitro charges": k}
    free = f"Weapon {next(k for k in range(2, 5) if not s.get(f'Weapon {k}'))}"; x = "#" + free[-1]
    more = lambda w, q=1: {free: w, "Qty" + x: q, "Battery" + x: 0}
    point = sheets.HARD_POINT[0]
    yield f"Third {stock} on an extra hardpoint", point + old, 0, 1, more(stock)
    if "Spinal Rail Cannon" in book.weapons and not size:
        p = sheets.num(book.weapons["Spinal Rail Cannon"]["Price"]) + g["Capacitor Grid"]
        yield "Spinal Rail Cannon and grid, both guns removed", p, qty * old, 1, {"Weapon 1": "Spinal Rail Cannon", "Qty": 1, "Capacitor": "Yes"}
        yield "Spinal Rail Cannon and grid, on 2 extra hardpoints", p + 3 * point, 0, 1, {**more("Spinal Rail Cannon"), "Capacitor": "Yes"}
    yield "Flywheel", g["Flywheel 10"], 0, 1, {"Flywheel": "Yes"}
    for lv, p in book.ecm.items():
        if lv: yield f"ECM {lv}", p, 0, 1, {"ECM level": lv}
    for w, r in book.weapons.items():          # each beside the stock guns, as none of them takes a hardpoint
        if r["Kind"] == "Gun" and r.get("Effect") and book.size(r) == size: yield w, sheets.num(r["Price"]), 0, 1, more(w)
    if "Stealth Hull" in g: yield "Stealth Hull", g["Stealth Hull"], 0, 1, {"Stealth Hull": "Yes"}
    if "Decoy" in g:
        for k in (1, 2, 4): yield f"Flare Canister and {k} decoy{'s' if k > 1 else ''}", g["Flare Canister"] + k * g["Decoy"], 0, 1, {"Decoys carried": k}


def upgrades(book, base):
    """The same for a sheet with prices by class: every weapon of the ship's main size in its largest hardpoint and in all of them, and each upgrade of its class."""
    d = D.from_ship(book, base); was = D.row(book, d); o = D.options(book, d["hull"]); size = book.size(book.weapons[d["guns"][0]["weapon"]])
    def go(what, **new):
        s = D.row(book, {**d, **new}); return what, s["Total price"] - was["Total price"], 0, 1, {c: v for c, v in s.items() if v != was.get(c) and c not in ("Ship", "Notes")}
    for w, r in book.weapons.items():
        if r["Kind"] == "Ammo" or book.size(r) != size or w == d["guns"][0]["weapon"] or sheets.num(r.get("Guns per hardpoint")) > 1 or w.startswith(("Spinal", "Missile Tube", "Siege Tube", "Rocket Tube")): continue
        gun = lambda g: {**g, "weapon": w}; lance = dict(lance=True) if sheets.LANCE in w else {}
        if not sheets.num(r.get("Hardpoints"), 1): yield go(w, guns=d["guns"] + [gun(d["guns"][0])]); continue
        yield go(f"1x {w}", guns=[gun(d["guns"][0])] + d["guns"][1:], **lance)
        every = [gun(g) if g["weapon"] == d["guns"][0]["weapon"] else g for g in d["guns"]]
        if every[1:] != d["guns"][1:]: yield go(f"{sum(g['weapon'] == w for g in every)}x {w}", guns=every, **lance)
    for f in D.LEVELS:
        for k in range(1, D.levels(book, d["hull"], f) + 1): yield go(D.TITLE[f].format(D.ARMORS[k] if f == "armor" else k), **{f: k})
    for f, x in o["gear"].items():
        if f == "recharge": yield go("Power field 1 with recharge", shield=1, recharge=True)
        elif f == "canister":
            for k in (1, 2, 4): yield go(f"Flare Canister and {k} decoy{'s' if k > 1 else ''}", canister=True, decoys=k)
        else: yield go(x["name"], **{f: True})
    for k in (1, 2, 4): yield go(f"Nitro, {k} charge{'s' if k > 1 else ''}", nitro=k)
    yield go(f"Extra hardpoint with {d['guns'][0]['weapon']}", extra=[1, 0, 0, 0], guns=d["guns"] + [d["guns"][0]])


PRICE = ["Ship", "Crew", "Component", "Price now (each)", "Win chance", "Change (points)", "Suggested price (each)", "Advice", "Extra cost %", "Against the guideline", "Wins %", "Losses %", "No result %",
         "Its captain", "Opponent's captain", "Unsettled (points)"]


def price(book, args):
    base = args.ship
    n, seed = args.fights or 20000, args.seed or 1
    rows = []; path = None
    todo = [("Stock ship", 0, 0, 1, {})] + list(candidates(book, base))
    per = PER_POINT          # a bigger class pays in proportion to the price of a ship with its basic guns
    if book.by_class: per = D.RATE[book.size(book.hulls[book.ships[base]["Hull"]]) + 1]
    elif book.size(book.weapons[book.ships[base]["Weapon 1"]]):
        s = book.ships[base]; per *= (sheets.num(s["Total price"]) if s["Hull $"] else 6 * sheets.num(s["Weapons $"])) / 12000      # where the book gives a hull no price, basic guns are a sixth of the ship, as on a Pinnace
    if args.only: todo = [t for t in todo if args.only.lower() in t[0].lower()]
    print(f"Each version of {base} fights the stock version, both flown as well as the simulator can.")
    for what, now, old, qty, change in todo:
        m = T.Match(*pair(book, base, change, args.crew), book.settings(), None, seed)
        r = m.solve(final=n, start=opening(book, args, base))
        none, a, b, ran = r["wins"][:4]
        chance = (a + (none + ran) / 2) / n; pts = 100 * (chance - 0.5)
        fits, advice = suggest(now, old, qty, pts, per)
        if what.startswith("Nitro"): fits, advice = "", "Wait"                  # used up in a chase: an even duel cannot price it
        elif fits < 0 < now: fits, advice = "", "Not worth it"
        extra, _, verdict = guideline(sheets.num(book.ships[base]["Total price"]), now, old, qty, pts)
        rows.append([base, args.crew, what, now, round(chance, 4), round(pts, 1), fits, advice, extra, verdict, round(a / n, 4), round(b / n, 4), round(none / n, 4),
                     T.advice(m.S, r["plans"][0], 0, m.sits[0]), T.advice(m.S, r["plans"][1], 1, m.sits[1]), round(100 * max(r["gain"]), 1)])
        print(f"  {what:32} {chance:6.1%} ({pts:+5.1f})  now ${now:,}  suggested {f"${fits:,.0f}" if fits != "" else "none"}  {advice}", flush=True)
        path = save("prices.csv", PRICE, rows[-1:])
    if path: print("Saved to", path)


def pair(book, base, change, crew="Standard"):
    return duel(book, dict(ship=base, change=change, crew=crew), dict(ship=base, crew=crew))


OPENING = {}


def opening(book, args, ship):
    """Good plans for the stock ship against itself, used as a head start for similar battles."""
    if ship not in OPENING:
        r = T.Match(*pair(book, ship, {}, args.crew), book.settings(), None, args.seed or 1).solve(final=1000)
        OPENING[ship] = [[p for _, p in r["plans"][k]] for k in (0, 1)]
    return OPENING[ship]


def duel(book, a, b):
    """Arrays for side a against side b. Each is dict(ship, change, crew, crew_change, goal, many)."""
    S, W = [], []
    for k, x in enumerate((a, b)):
        for _ in range(x.get("many", 1)):
            row, guns = book.ship(x["ship"], x.get("crew", "Standard"), k, k, x.get("goal", E.CRIPPLE), len(S), x.get("change"), x.get("crew_change"))
            S.append(row); W += guns
    return np.array(S, np.int64), np.array(W, np.int64)


CHECK = ["Test", "Side A", "Side B", "Side A win %", "Side B win %", "Draw %", "Average rounds", "Median rounds", "Middle 80% of fights",
         "Reached boarding range %", "Missiles fired by A", "Missile hit %", "A broke off %", "A broke off and got away %", "A escaped %", "Side A tactics", "Side B tactics", "Unsettled (points)",
         "How fights ended", "Fuel burns, side A", "Fuel burns, side B",
         *(f"{what}, side {k}" for k in "AB" for what in ("Nitro used", "Missiles used", "Rockets used", "Flares used", "DP lost %")),
         *(f"{what}, side {k}" for k in "AB" for what in ("Decoys used", "Missiles blinded by ECM")),
         *(f"Resisted attacks that took hold, side {k}" for k in "AB"), *(f"{what}, side {k}" for k in "AB" for what in CONTACT), *(f"{what}, side {k}" for k in "AB" for what in BURNS)]


def run_check(book, args, test, na, a, nb, b, file="checks.csv", orders=None, **settings):
    """`orders` fixes some of a side's orders; `settings` changes start or start_charged."""
    n = args.fights or 20000
    G = book.settings()
    for k, v in settings.items(): G[E.SETTINGS.index(k)] = v
    m = T.Match(*duel(book, a, b), G, orders, args.seed or 1)
    small = {a['ship'], b['ship']} & {args.ship, 'Night Raid'} and a.get('many', 1) == b.get('many', 1) == 1
    r = m.solve(final=n, start=opening(book, args, args.ship) if small else None)
    none, wa, wb, ran = r["wins"][:4]; o = r["out"][m.S[:, E.SIDE] == 0].sum(0)
    row = [test, na, nb, round(wa / n, 4), round(wb / n, 4), round((none + ran) / n, 4), round(r["rounds"], 1), lasted(r, .5),
           f"{lasted(r, .1)} to {lasted(r, .9)}", round(max(r["out"][:, E.O_NEAR]) / n, 3), round(o[E.O_LAUNCH] / n, 2),
           round(o[E.O_MHIT] / o[E.O_LAUNCH], 3) if o[E.O_LAUNCH] else "", round(o[E.O_RAN] / n, 3),
           round(o[E.O_ESC] / o[E.O_RAN], 3) if o[E.O_RAN] else "", round(o[E.O_ESC] / n, 3),
           T.advice(m.S, r["plans"][0], 0, m.sits[0]), T.advice(m.S, r["plans"][1], 1, m.sits[1]), round(100 * max(r["gain"]), 1),
           ended(r)] + [round(r["out"][m.S[:, E.SIDE] == k, E.O_FUEL].sum() / n, 2) for k in (0, 1)] + used_up(m.S, r)
    row += [round(r["out"][m.S[:, E.SIDE] == k, c].sum() / n, 2) for k in (0, 1) for c in (E.O_DECOY, E.O_SOFT)]
    row += [round(r["out"][m.S[:, E.SIDE] == k, E.O_AFFECT].sum() / n, 2) for k in (0, 1)]
    for k in (0, 1): row += contact(r["out"][m.S[:, E.SIDE] == k].sum(0), n)
    for k in (0, 1): row += burned(r["out"][m.S[:, E.SIDE] == k].sum(0), n * int((m.S[:, E.SIDE] == k).sum()))
    print(f"  {test:18} {na + ' v ' + nb:66} A {row[3]:6.1%}  B {row[4]:6.1%}  draw {row[5]:6.1%}  rounds {row[6]:5.1f} (half by {row[7]})", flush=True)
    save(file, CHECK, [row])
    if file == "rivals.csv":
        save("lengths.csv", ["Test", "Side A", "Side B", "Round", "Fights that ended in this round %"],
             [[test, na, nb, k, round(x / n, 4)] for k, x in enumerate(r["length"]) if x])
    return r


def rivals(book, args):
    for q in book.opponents:
        many = sheets.num(q.get("How many"), 1)
        run_check(book, args, "Standard opponent", args.ship, dict(ship=args.ship), f"{q['Opponent']} ({many}x {q['Ship']})",
                  dict(ship=q["Ship"], crew=q.get("Crew") or "Standard", many=many), "rivals.csv")
        run_check(book, args, "Escape", f"{args.ship}, escape", dict(ship=args.ship, goal=E.ESCAPE), f"{q['Opponent']} ({many}x {q['Ship']})",
                  dict(ship=q["Ship"], crew=q.get("Crew") or "Standard", many=many), "rivals.csv")


EASY = {"Pilot bonus": 2, "Engineer bonus": 2}
SKILLS = [("+2, level 1", 2, 1), ("+4, level 2", 4, 2), ("+6, level 3", 6, 3), ("+8, level 4", 8, 4)]


def electronics(p, go):
    """Each electronic device against the kind of enemy it is meant for, and against the same enemy without it."""
    ship = lambda name=p, **k: dict(ship=name, crew="Everyday crew", **k); fit = lambda c, **k: ship(change=c, **k)
    jam = lambda n: {"Jammer level": n}; hide = {"Stealth Hull": "Yes"}; suite = {"Sensor Suite": "Yes"}; ecm = lambda n: {"ECM level": n}; decoys = lambda n: {"Decoys carried": n}
    gear = {"nothing added": {}, "Jammer 1": jam(1), "Jammer 2": jam(2), "Jammer 3": jam(3), "Stealth Hull": hide, "1 decoy": decoys(1), "2 decoys": decoys(2), "4 decoys": decoys(4),
            "ECM 1": ecm(1), "ECM 3": ecm(3), "Stealth Hull and Jammer 2": {**hide, **jam(2)}}
    tube = {"Weapon 2": "Missile Tube", "Qty#2": 1, "Battery#2": 0, "Missiles carried": 4}
    for test, foe, enemy, which in (
            ("Electronics v guns", p, ship(), ("Stealth Hull", "1 decoy", "2 decoys", "4 decoys", "Jammer 3")),
            ("Electronics v a suite", f"{p}, Sensor Suite", fit(suite), ("nothing added", "Jammer 1", "Jammer 3", "Stealth Hull")),
            ("Electronics v ECM", f"{p}, ECM 3", fit(ecm(3)), ("nothing added", "Jammer 1", "Jammer 2", "Jammer 3")),
            ("Electronics v lasers", "Laser Pinnace", ship("Laser Pinnace"), ("nothing added", "Stealth Hull", "2 decoys")),
            ("Electronics v laser and suite", "Laser Pinnace, Sensor Suite", ship("Laser Pinnace", change=suite), ("nothing added", "Jammer 2", "Stealth Hull", "Stealth Hull and Jammer 2")),
            ("Electronics v missiles", f"{p} + tube, 4 missiles", fit(tube), ("nothing added", "ECM 1", "Stealth Hull", "2 decoys"))):
        for n in which: go(test, f"{p}, {n}", fit(gear[n]), foe, enemy)
    both = {**suite, **ecm(3)}
    for rea in (5, 10): go("Sensor operator's time", f"{p}, Sensor Suite and ECM 3, operator with {rea} REA", fit(both, crew_change={"Sensor Ops REA": rea}), p, ship())
    for n in ("nothing added", "Stealth Hull", "2 decoys"): go("Electronics in a chase", f"{p}, always runs, {n}", fit(gear[n], goal=E.ESCAPE), p, ship(), orders={0: {E.P_RANGE: 30}})


def resisted(book, p, go):
    """Resisted attacks added to a stock ship: in an even fight, against protection, against every standard opponent, and to stop a runner."""
    ship = lambda name=p, **k: dict(ship=name, crew="Everyday crew", **k); fit = lambda c, **k: ship(change=c, **k)
    add = lambda w, **k: {"Weapon 2": w, "Qty#2": 1, "Battery#2": 0, **k}; kinds = {w: r["Effect"] for w, r in book.weapons.items() if r["Kind"] == "Gun" and r.get("Effect")}
    if not kinds: return
    guard = lambda e: "Computer Firewall" if "virus" in e else "Anti-Grapple" if e in ("tractor beam", "harpoon") else "EMP Shielding"
    for w in kinds: go("Resisted attacks", f"{p} + {w}", fit(add(w)), p, ship())
    for w, e in kinds.items(): go("Resisted v protection", f"{p} + {w}", fit(add(w)), f"{p}, {guard(e)}", fit({guard(e): "Yes"}))
    for w in ("Tractor Beam", "Heavy EMP Cannon"): go("Resisted in place of a gun", f"{p}, one gun swapped for {w}", fit(add(w, Qty=1)), p, ship())
    runner = ship(goal=E.ESCAPE); flee = {0: {E.P_RANGE: 30}}
    for w in (None, "Tractor Beam", "Harpoon", "Systems Virus"): go("Resisted in a chase", f"{p}, always runs", runner, f"{p} + {w}" if w else f"{p}, nothing added", fit(add(w)) if w else ship(), orders=flee)
    tube = lambda **k: add("Missile Tube", **k)
    for n, c in (("4 missiles", {"Missiles carried": 4}), ("4 parasites", {"Parasites carried": 4}), ("2 parasites and 2 missiles", {"Parasites carried": 2, "Missiles carried": 2})): go("Parasites", f"{p} + tube, {n}", fit(tube(**c)), p, ship())
    drone = {"Search Drone": "Yes"}; suite = {"Sensor Suite": "Yes"}
    for n, c, f, foe in (("Sensor Suite", suite, p, {}), ("Sensor Suite and Search Drone", {**suite, **drone}, p, {}), ("nothing added", {}, f"{p}, Stealth Hull", {"Stealth Hull": "Yes"}), ("Search Drone", drone, f"{p}, Stealth Hull", {"Stealth Hull": "Yes"}),
                         ("Search Drone", drone, f"{p}, ECM 3", {"ECM level": 3})): go("Search drone", f"{p}, {n}", fit(c), f, fit(foe))
    for q in book.opponents:
        many = sheets.num(q.get("How many"), 1); foe = dict(ship=q["Ship"], crew="Everyday crew", many=many)
        for w in (None, *kinds): go("Resisted v opponents", f"{p} + {w}" if w else f"{p}, nothing added", fit(add(w)) if w else ship(), f"{q['Opponent']} ({many}x {q['Ship']})", foe)


def contact_checks(book, p, go):
    """Round 6: System Failure, boarding, ramming, and fights above Pinnace class."""
    ship = lambda name=p, **k: dict(ship=name, **k); always = lambda **k: {0: {getattr(E, "P_" + n.upper()): v for n, v in k.items()}}
    go("System Failure", f"{p}, no gambling allowed", ship(), p, ship(), gambling=0)
    for n, v in (("never gambles", E.NO_GAMBLE), ("gambles at 16 or more", E.LAST_RESORT), ("gambles at 8 or more", E.GAMBLE_EARLY)): go("System Failure", f"{p}, {n}", ship(), p, ship(), orders=always(gamble=v))
    for n in (24, 32): go("System Failure", f"{p}, out at {n} disruption in all, no gambling", ship(), p, ship(), gambling=0, fight_on=n)
    go("Boarding", "Malice Maybe, board", ship("Malice Maybe", goal=E.BOARD), "Bananarama", ship("Bananarama"))
    if "Boarding Pinnace" not in book.ships: return
    kit = {k: book.ships["Boarding Pinnace"][k] for k in ("Aggressive Grappler", "Boarding Penetrator", "Marines")}; pirate = ship("Boarding Pinnace", goal=E.BOARD)
    go("Boarding", "Malice Maybe with boarding gear, board", ship("Malice Maybe", goal=E.BOARD, change=kit), "Bananarama", ship("Bananarama"))
    go("Boarding", f"{p}, board, no gear", ship(goal=E.BOARD), p, ship())
    for n, c in (("", {}), (", Anti-Grapple", {"Anti-Grapple": "Yes"}), (", 4 marines", {"Marines": 4}), (", Security System", {"Security System": "Yes"}), (", Generator 500", {"Power Field": 500})): go("Boarding", "Boarding Pinnace, board", pirate, p + n, ship(change=c))
    go("Boarding", "Boarding Pinnace, board or nothing", dict(pirate, change={"Weapon 1": None}), p, ship())
    go("Boarding", "Boarding Pinnace, board", pirate, f"{p}, always runs", ship(goal=E.ESCAPE), orders={1: {E.P_RANGE: 30}})
    for n in ("Merchant Clipper", "Armed Galleon", "Watch Station"): go("Boarding", "Boarding Pinnace, board", pirate, n, ship(n))
    go("Boarding", "3x Boarding Pinnace, board", dict(pirate, many=3), "Armed Galleon", ship("Armed Galleon"))
    ram = {0: {E.P_RANGE: 0, E.P_POST: E.OFFENSE, E.P_TOUCH: E.RAM}}
    for a, b in ((p, p), ("Bananarama", "Malice Maybe"), ("Merchant Clipper", p), (p, "Merchant Clipper"), ("Armed Galleon", "Merchant Clipper")): go("Ramming", f"{a}, always rams", ship(a), b, ship(b), orders=ram)
    go("Ramming", "Bananarama, as it likes", ship("Bananarama"), "Malice Maybe", ship("Malice Maybe"))
    tube = {"Weapon 2": "Missile Tube", "Qty#2": 1, "Battery#2": 0, "Missiles carried": 4}
    for n in (1, 2, 4): go("Larger ships", f"{n}x {p}", ship(many=n), "Merchant Clipper", ship("Merchant Clipper"))
    go("Larger ships", "Echo Praxis", ship("Echo Praxis"), "Merchant Clipper", ship("Merchant Clipper"))
    go("Larger ships", "Merchant Clipper", ship("Merchant Clipper"), "Merchant Clipper", ship("Merchant Clipper"))
    go("Larger ships", f"6x {p} with a tube and 4 missiles", ship(change=tube, many=6), "Armed Galleon", ship("Armed Galleon"))
    go("Larger ships", "Armed Galleon", ship("Armed Galleon"), "Armed Galleon", ship("Armed Galleon"))
    for foe in ("Armed Galleon", "Watch Station"):
        for n, v in (("aims at the hull", E.AT_HULL), ("aims at the exposed component", E.AT_PART)): go("Larger ships", f"4x Merchant Clipper, {n}", ship("Merchant Clipper", many=4), foe, ship(foe), orders=always(part=v))


def class_checks(book, p, go):
    """Weapons for each class above Pinnace: whether equal fights go like a Pinnace duel, and what bigger ships do to smaller ones."""
    ship = lambda name=p, **k: dict(ship=name, **k)
    if "Gun Clipper" not in book.ships: return
    guns = [n for n in book.ships if n.startswith("Gun ")]
    for n in guns: go("Weapon classes, equal ships", n, ship(n), n, ship(n))
    go("Weapon classes, equal ships", "Gun Corvette, 2 guns", ship("Gun Corvette", change={"Qty": 2}), "Gun Corvette, 2 guns", ship("Gun Corvette", change={"Qty": 2}))
    for many, small, big in ((2, p, "Gun Sloop"), (4, p, "Gun Clipper"), (2, "Gun Sloop", "Gun Clipper"), (5, "Gun Clipper", "Gun Galleon"), (5, "Gun Galleon", "Gun Behemoth")):
        go("Weapon classes, equal money", f"{many}x {small}", ship(small, many=many), big, ship(big))
    go("Weapon classes, old guns", "Gun Clipper", ship("Gun Clipper"), "Merchant Clipper", ship("Merchant Clipper"))
    for n in ("Gun Clipper", "Gun Galleon"):
        c = sheets.CLASSES[book.size(book.hulls[book.ships[n]["Hull"]])]; armor, dr, pen = book.armors["Hex-Grid"]
        go("Weapon classes, armor", f"{n}, Hex-Grid", ship(n, change={"Armor DR": dr, "PEN Def": pen}), n, ship(n))
        size = sheets.num(book.weapons[f"{c} Torpedo"]["Damage"]) // sheets.num(book.weapons["Missile"]["Damage"])
        go("Weapon classes, armor", f"{n}, Hex-Grid {size}x as strong", ship(n, change={"Armor DR": dr * size, "PEN Def": pen * size}), n, ship(n))
        go("Weapon classes, torpedoes", f"{n} + tube, 2 torpedoes", ship(n, change={"Weapon 2": f"{c} Torpedo Tube", "Qty#2": 1, "Battery#2": 0, "Missiles carried": 2}), n, ship(n))


def checks(book, args):
    p = args.ship; stock = dict(ship=p); lasers = {"Weapon 1": "Knife Laser"}
    go = lambda *x, **o: None if args.only and args.only.lower() not in x[0].lower() else run_check(book, args, *x, **o)
    for s in (p, "Night Raid", "Laser Pinnace", "Proxima Raider"):
        if s in book.ships: go("Mirror match", s, dict(ship=s), s, dict(ship=s))
    g3 = {"Gunner level": 3}; one = {"Gunner level": 3, "Gunner 2 bonus": 4, "Gunner 2 level": 2, "Gunner 2 initiative": 2, "Gunner 2 REA": 12}
    ace = {f"{w} {x}": v for w in ("Gunner", "Pilot", "Engineer") for x, v in (("bonus", 6), ("level", 3))}
    for n, c in (("one gunner level 3", one), ("both gunners level 3", g3), ("pilot level 3", {"Pilot level": 3}), ("pilot +6 level 3", {"Pilot level": 3, "Pilot bonus": 6}),
                 ("gunners +6 level 3", {"Gunner level": 3, "Gunner bonus": 6}), ("whole crew +6 level 3", ace)):
        go("Crew skill", f"{p}, {n}", dict(ship=p, crew_change=c), p, stock)
    go("Skill v hardware", f"{p}, whole crew +6 level 3", dict(ship=p, crew_change=ace), "Night Raid", dict(ship="Night Raid"))
    for n, b, l in SKILLS:                     # both ships get the same crew, so only the component differs
        c = {"Engineer bonus": b, "Engineer level": l}
        for what, ch, foe in (("Flywheel", {"Flywheel": "Yes"}, {}), ("Capacitor, 2x Knife Laser", {**lasers, "Capacitor": "Yes"}, lasers),
                              ("Shield recharge on a 500 field", {"Power Field": 500, "Shield Recharge": "Yes"}, {"Power Field": 500})):
            go("Engineering", f"{what}, engineers {n}", dict(ship=p, change=ch, crew_change=c), "same without it", dict(ship=p, change=foe, crew_change=c))
    for n, b, l in SKILLS:
        c = {"Sensor Ops bonus": b, "Sensor Ops level": l}
        for what, ch in (("Sensor Suite", {"Sensor Suite": "Yes"}), ("ECM 1", {"ECM level": 1}), ("ECM 3", {"ECM level": 3})):
            go("Electronic warfare", f"{what}, operator {n}", dict(ship=p, change=ch, crew_change=c), p, stock)
    tube = lambda gun, **k: {("Weapon 2" if gun else "Weapon 1"): "Missile Tube", **({"Qty#2": 1, "Battery#2": 0} if gun else {}), **k}
    for n, k in ((1, "Missiles carried"), (2, "Missiles carried"), (4, "Missiles carried"), (4, "Rockets carried"), (10, "Rockets carried")):
        go("Missiles", f"{p} + tube, {n} {k.split()[0].lower()}", dict(ship=p, change=tube(1, **{k: n})), p, stock)
    for n in (1, 2, 4):
        go("Missiles", f"{p}, one gun swapped for a tube, {n} missiles", dict(ship=p, change=tube(1, **{"Qty": 1, "Missiles carried": n})), p, stock)
    for f in (0, 1, 2, 4):
        go("Flares", f"{p} + tube, 4 missiles", dict(ship=p, change=tube(1, **{"Missiles carried": 4})), f"{p}, {f} flares", dict(ship=p, change={"Flares carried": f}))
    help_ = lambda who, b, l: {f"{who} bonus": b, f"{who} level": l}
    for b, l in ((2, 2), (4, 2)):
        go("Assistant engineer", f"{p}, assistant +{b} level {l}", dict(ship=p, crew_change=help_("Assistant", b, l)), p, stock)
        go("Captain", f"{p}, captain +{b}", dict(ship=p, crew_change=help_("Captain", b, l)), p, stock)
    for rea in (10, 15):
        alone = {"One-person": "Yes", "Engineer level": 0, "Pilot REA": rea}
        go("One-person fighter", f"Proxima Raider, one person with {rea} REA", dict(ship="Proxima Raider", crew_change=alone), "Proxima Raider, full crew", dict(ship="Proxima Raider"))
        go("One-person fighter", f"2x Proxima Raider, one person each with {rea} REA", dict(ship="Proxima Raider", crew_change=alone, many=2), p, stock)
    go("Breaking off", f"{p}, may run", dict(ship=p, goal=E.CRIPPLE_OR_RUN), p, stock)
    go("Breaking off", f"{p}, may run", dict(ship=p, goal=E.CRIPPLE_OR_RUN), "Night Raid", dict(ship="Night Raid"))
    go("Breaking off", f"{p}, never runs", stock, "Night Raid", dict(ship="Night Raid"))
    go("Escape", "Bananarama, escape", dict(ship="Bananarama", goal=E.ESCAPE), "Malice Maybe", dict(ship="Malice Maybe"))
    go("Escape", "Bananarama, fight", dict(ship="Bananarama"), "Malice Maybe", dict(ship="Malice Maybe"))
    go("Escape", "Bananarama, escape", dict(ship="Bananarama", goal=E.ESCAPE), "Night Raid", dict(ship="Night Raid"))
    go("Escape", "Bananarama, fight", dict(ship="Bananarama"), "Night Raid", dict(ship="Night Raid"))
    go("Escape", f"{p}, escape", dict(ship=p, goal=E.ESCAPE), p, stock)
    run = dict(ship=p, goal=E.ESCAPE); burn = {E.P_ENG: E.E_BURN}
    for d in (2, 5): go("Escape", f"{p}, escape, starting {d} ticks apart", run, p, stock, start=d)
    go("Escape", f"{p}, escape, chaser burns", run, p, stock, orders={1: burn})
    go("Escape", f"{p}, escape, both burn", run, p, stock, orders={0: burn, 1: burn})
    prey = dict(ship=p, goal=E.ESCAPE, crew_change=EASY)       # a merchant that never turns to fight
    for name, ship, change in ((p, p, {}), ("Caravel, 2x 20mm Chain", "Butterfly Bullet", {"Weapon 2": None, "Power Field": 0}), ("Butterfly Bullet", "Butterfly Bullet", {})):
        for k in (0, 1, 2, 4):
            go("Pirate chase", f"{p}, always runs", prey, f"{name}, {k} nitro", dict(ship=ship, change={**change, "Nitro charges": k}, crew_change=EASY), orders={0: {E.P_RANGE: 30}})
    electronics(p, go)
    resisted(book, p, go)
    go("Ambush", f"{p}, starting 1 tick apart", stock, "Laser Pinnace", dict(ship="Laser Pinnace"), start=1)
    contact_checks(book, p, go)
    class_checks(book, p, go)
    rail = dict(ship=p, change={"Weapon 1": "Rail Cannon (prototype)"})
    go("Slow weapon", "2x prototype rail cannon, starts uncharged", rail, p, stock)
    go("Slow weapon", "2x prototype rail cannon, starts charged", rail, p, stock, start_charged=1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("job", choices=("battle", "watch", "price", "rivals", "checks")); ap.add_argument("spreadsheet")
    ap.add_argument("--fights", type=int, help="fights to run, instead of the number on the sheet")
    ap.add_argument("--seed", type=int); ap.add_argument("--fixed", action="store_true", help="captains keep one plan all fight")
    ap.add_argument("--ship", help="ship to use for price, rivals and checks; a Pinnace if left out")
    ap.add_argument("--crew", default="Standard", help="crew on both ships when pricing")
    ap.add_argument("--only", help="run only the price or check with this in its name")
    a = ap.parse_args(); b = sheets.Book(a.spreadsheet); a.ship = a.ship or ("Stock Pinnace" if b.by_class else "The Last Minute")
    if a.job == "checks" and b.by_class: raise SystemExit('The checks use ships and weapons of the old rules. Run them on "docs/rebalance/Ships and Battle Setup, old rules.xlsx".')
    {"battle": battle, "watch": watch, "price": price, "rivals": rivals, "checks": checks}[a.job](b, a)
