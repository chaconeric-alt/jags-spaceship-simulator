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
import engine as E, sheets, story, tactics as T

HERE = os.path.dirname(os.path.abspath(__file__))
BATTLES = ["Battle ID", "Run at", "Battle name", "Side A", "Side B", "Side A price", "Side B price", "Fights",
           "Side A wins", "Side B wins", "Escapes", "No result", "Side A win %", "Side B win %", "Margin of error",
           "Average rounds", "Side A DP lost %", "Side B DP lost %", "Starting distance", "Seed", "Simulator version", "Notes",
           "Draw %", "Median rounds", "Middle 80% of fights", "Reached boarding range %"]
SHIPS = ["Battle ID", "Side", "Ship", "How many", "Setup", "Crew", "Range held", "Posture", "Engineer", "Survived %",
         "Shots fired", "Hit %", "Damage dealt", "Damage taken", "Average range", "First disrupted",
         "Missiles fired", "Missile hit %", "Broke off %"]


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


def setup_text(s):
    guns = [f"{sheets.num(s.get('Qty' + x), 1)}x {s[f'Weapon {k}']}" for k, x in ((1, ""), (2, "#2"), (3, "#3"), (4, "#4")) if s.get(f"Weapon {k}")]
    extra = [k for k in ("MIL Hardening", "Shield Recharge", "Sensor Suite", "Flywheel", "Capacitor") if s.get(k) == "Yes"]
    extra += [f"{k} {sheets.num(s[k]):+d}" for k in ("Move +", "Off +", "Def +") if sheets.num(s.get(k))]
    extra += [f"{sheets.num(s[k])} {k.lower()}" for k in ("Missiles carried", "Rockets carried", "Nitro charges") if sheets.num(s.get(k))]
    if sheets.num(s.get("ECM level")): extra.append(f"ECM {sheets.num(s['ECM level'])}")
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
    none, a, b, ran, esc = (int(x) for x in r["wins"])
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
           (none + ran) / n, lasted(r, .5), f"{lasted(r, .1)} to {lasted(r, .9)}", round(max(r["out"][:, E.O_NEAR]) / n, 3)]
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
                          round(o[E.O_LAUNCH] / n / c, 2), round(o[E.O_MHIT] / o[E.O_LAUNCH], 3) if o[E.O_LAUNCH] else "", round(o[E.O_RAN] / n / c, 3)])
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


# The old price scale for a Pinnace, from the Weapons tab of "Space Ships": points of win chance to dollars.
SCALE = [(0, 0), (10, 2500), (15, 4200), (20, 5000), (30, 10000)]


def guideline(ship_price, now, old, qty, pts):
    """The price guideline: spending 10% of a ship's price on combat should win about 10% more fights,
    and twice the price should win nearly always. Returns extra cost %, price that fits, verdict."""
    extra = 100 * (now - old) * qty / ship_price
    fits = old + pts / 100 * ship_price / qty if abs(pts) >= 1 else old
    expect = max(-48, min(48, extra))             # nobody can gain more than 50 points on an even fight
    verdict = "Near win limit" if pts > 40 and extra > 40 else "Fits" if abs(pts - expect) <= 7.5 else "Underpriced" if pts > expect else "Overpriced"
    return round(extra, 1), round(fits, -2), verdict


def worth(points):
    """Dollars for a gain in win chance. Past 30 points the scale has no figure, so this stops at $10,000."""
    x, y = zip(*SCALE)
    return float(np.sign(points) * np.interp(abs(points), x, y))


BATTERY_0 = {"Lureax Laser Lance": 20000}      # costs more beside other guns than in a battery of its own


def candidates(book, base):
    """(what changes, price asked, price already in the stock ship, how many, sheet columns to change)"""
    s = book.ships[base]; stock = s["Weapon 1"]; qty = sheets.num(s["Qty"], 1)
    old = sheets.num(book.weapons[stock]["Price"])
    for w, r in book.weapons.items():
        if r["Kind"] != "Gun" or w == stock: continue
        now = BATTERY_0.get(w, sheets.num(r["Price"]))
        yield f"1x {w}", now, old, 1, {"Qty": qty - 1, "Weapon 2": w, "Qty#2": 1, "Battery#2": 0}
        yield f"{qty}x {w}", now, old, qty, {"Weapon 1": w}
    for n, (p, dr, pen) in book.armors.items():
        if n != s["Armor"]: yield f"{n} armor", p, 0, 1, {"Armor DR": dr, "PEN Def": pen}
    for n, (p, f) in book.shields.items():
        if f: yield f"{n} shield", p, 0, 1, {"Power Field": f}
    n, (p, f) = next((n, v) for n, v in book.shields.items() if v[1])
    g = book.gear
    yield f"{n} with recharge", p + g["Shield Recharge Module"], 0, 1, {"Power Field": f, "Shield Recharge": "Yes"}
    yield "MIL Hardening (20% of DP)", g["MIL Hardening"], 0, 1, {"Buffer Points": sheets.num(s["DP"]) // 5}
    for c, n in (("Move limit", "Move +1"), ("Off limit", "Offense +1"), ("Def limit", "Defense +1")):
        yield n, book.plus_one, 0, 1, {c: sheets.num(s[c]) + 1}
    yield "Sensor Suite", g["Sensor Suite"], 0, 1, {"Sensor Suite": "Yes"}
    yield "Flywheel", g["Flywheel 10"], 0, 1, {"Flywheel": "Yes"}
    for lv, p in book.ecm.items():
        if lv: yield f"ECM {lv}", p, 0, 1, {"ECM level": lv}


PRICE = ["Ship", "Component", "Price now (each)", "Win chance", "Change (points)", "Old-scale price (each)", "Extra cost %", "Guideline price (each)", "Against the guideline", "Wins %", "Losses %", "No result %",
         "Its captain", "Opponent's captain", "Unsettled (points)"]


def price(book, args):
    base = args.ship
    n, seed = args.fights or 20000, args.seed or 1
    rows = []; path = None
    todo = [("Stock ship", 0, 0, 1, {})] + list(candidates(book, base))
    if args.only: todo = [t for t in todo if args.only.lower() in t[0].lower()]
    print(f"Each version of {base} fights the stock version, both flown as well as the simulator can.")
    for what, now, old, qty, change in todo:
        m = T.Match(*pair(book, base, change), book.settings(), None, seed)
        r = m.solve(final=n, start=opening(book, args, base))
        none, a, b, ran, _ = r["wins"]
        chance = (a + (none + ran) / 2) / n; pts = 100 * (chance - 0.5)
        fair = old + worth(pts) / qty if abs(pts) >= 1 else old
        cap = "over " if pts > 30 else ""
        extra, fits, verdict = guideline(sheets.num(book.ships[base]["Total price"]), now, old, qty, pts)
        rows.append([base, what, now, round(chance, 4), round(pts, 1), f"{cap}{round(fair, -2):.0f}", extra, fits, verdict, round(a / n, 4), round(b / n, 4), round(none / n, 4),
                     T.advice(m.S, r["plans"][0], 0, m.sits[0]), T.advice(m.S, r["plans"][1], 1, m.sits[1]), round(100 * max(r["gain"]), 1)])
        print(f"  {what:32} {chance:6.1%} ({pts:+5.1f})  now ${now:,}  guideline ${fits:,.0f}  {verdict}", flush=True)
        path = save("prices.csv", PRICE, rows[-1:])
    if path: print("Saved to", path)


def pair(book, base, change):
    a = dict(ship=base, change=change)
    return duel(book, a, dict(ship=base))


OPENING = {}


def opening(book, args, ship):
    """Good plans for the stock ship against itself, used as a head start for similar battles."""
    if ship not in OPENING:
        r = T.Match(*pair(book, ship, {}), book.settings(), None, args.seed or 1).solve(final=1000)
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
         "Reached boarding range %", "Missiles fired by A", "Missile hit %", "A broke off %", "A broke off and got away %", "A escaped %", "Side A tactics", "Side B tactics", "Unsettled (points)"]


def run_check(book, args, test, na, a, nb, b, file="checks.csv", orders=None, **settings):
    """`orders` fixes some of a side's orders; `settings` changes start or start_charged."""
    n = args.fights or 20000
    G = book.settings()
    for k, v in settings.items(): G[E.SETTINGS.index(k)] = v
    m = T.Match(*duel(book, a, b), G, orders, args.seed or 1)
    small = {a['ship'], b['ship']} & {args.ship, 'Night Raid'} and a.get('many', 1) == b.get('many', 1) == 1
    r = m.solve(final=n, start=opening(book, args, args.ship) if small else None)
    none, wa, wb, ran, _ = r["wins"]; o = r["out"][m.S[:, E.SIDE] == 0].sum(0)
    row = [test, na, nb, round(wa / n, 4), round(wb / n, 4), round((none + ran) / n, 4), round(r["rounds"], 1), lasted(r, .5),
           f"{lasted(r, .1)} to {lasted(r, .9)}", round(max(r["out"][:, E.O_NEAR]) / n, 3), round(o[E.O_LAUNCH] / n, 2),
           round(o[E.O_MHIT] / o[E.O_LAUNCH], 3) if o[E.O_LAUNCH] else "", round(o[E.O_RAN] / n, 3),
           round(o[E.O_ESC] / o[E.O_RAN], 3) if o[E.O_RAN] else "", round(o[E.O_ESC] / n, 3),
           T.advice(m.S, r["plans"][0], 0, m.sits[0]), T.advice(m.S, r["plans"][1], 1, m.sits[1]), round(100 * max(r["gain"]), 1)]
    print(f"  {test:18} {na + ' v ' + nb:66} A {row[3]:6.1%}  B {row[4]:6.1%}  draw {row[5]:6.1%}  rounds {row[6]:5.1f} (half by {row[7]})", flush=True)
    save(file, CHECK, [row])


def rivals(book, args):
    for q in book.opponents:
        many = sheets.num(q.get("How many"), 1)
        run_check(book, args, "Standard opponent", args.ship, dict(ship=args.ship), f"{q['Opponent']} ({many}x {q['Ship']})",
                  dict(ship=q["Ship"], crew=q.get("Crew") or "Standard", many=many), "rivals.csv")
        run_check(book, args, "Escape", f"{args.ship}, escape", dict(ship=args.ship, goal=E.ESCAPE), f"{q['Opponent']} ({many}x {q['Ship']})",
                  dict(ship=q["Ship"], crew=q.get("Crew") or "Standard", many=many), "rivals.csv")


SKILLS = [("+2, level 1", 2, 1), ("+4, level 2", 4, 2), ("+6, level 3", 6, 3), ("+8, level 4", 8, 4)]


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
    for n, k in ((1, "Missiles carried"), (2, "Missiles carried"), (4, "Missiles carried"), (4, "Rockets carried"), (10, "Rockets carried")):
        go("Missiles", f"{p} + tube, {n} {k.split()[0].lower()}", dict(ship=p, change={"Weapon 2": "Missile Tube", "Qty#2": 1, "Battery#2": 0, k: n}), p, stock)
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
    go("Ambush", f"{p}, starting 1 tick apart", stock, "Laser Pinnace", dict(ship="Laser Pinnace"), start=1)
    go("Boarding", "Malice Maybe, board", dict(ship="Malice Maybe", goal=E.BOARD), "Bananarama", dict(ship="Bananarama"))
    rail = dict(ship=p, change={"Weapon 1": "Rail Cannon (prototype)"})
    go("Slow weapon", "2x prototype rail cannon, starts uncharged", rail, p, stock)
    go("Slow weapon", "2x prototype rail cannon, starts charged", rail, p, stock, start_charged=1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("job", choices=("battle", "watch", "price", "rivals", "checks")); ap.add_argument("spreadsheet")
    ap.add_argument("--fights", type=int, help="fights to run, instead of the number on the sheet")
    ap.add_argument("--seed", type=int); ap.add_argument("--fixed", action="store_true", help="captains keep one plan all fight")
    ap.add_argument("--ship", default="The Last Minute", help="ship to use for price, rivals and checks")
    ap.add_argument("--only", help="run only the price or check with this in its name")
    a = ap.parse_args()
    {"battle": battle, "watch": watch, "price": price, "rivals": rivals, "checks": checks}[a.job](sheets.Book(a.spreadsheet), a)
