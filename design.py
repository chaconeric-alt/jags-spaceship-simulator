"""Ship designs: works out a design's statistics and price the way the Ships tab does, and writes it to the tab as a row."""
import io, math, re, zipfile
from xml.etree import ElementTree
from xml.sax.saxutils import escape
import openpyxl
import sheets
from sheets import num

MARK = "Designed in the viewer"            # in the Notes column, so a design is known as one wherever the sheet goes
LEVELS = {"armor": ("Armor level", "Armor"), "shield": ("Field level", "Power field"), "hardening": ("Hardening level", "Hull hardening"), "engine": ("Engine level", "Engine upgrade"),
          "ecm": ("ECM level", "ECM"), "jammer": ("Jammer level", "Jammer")}      # field: (Ships column, name on the Upgrades tab). A jammer costs the same for each level
GEAR = {"suite": ("Suite", "Sensor suite"), "screen": ("Screen", "Missile screen"),
        **{f: (n, n) for f, n in dict(recharge="Shield Recharge", stealth="Stealth Hull", flywheel="Flywheel", capacitor="Capacitor", canister="Flare Canister", drone="Search Drone", firewall="Computer Firewall", slick="Anti-Grapple",
                                      shielding="EMP Shielding", grappler="Aggressive Grappler", penetrator="Boarding Penetrator", guard="Security System").items()}}
EACH = {"nitro": ("Nitro charges", "Nitro charge", 99), "fuel": ("Extra fuel", "Extra fuel", 99), "missiles": ("Missiles carried", "Missile", 999), "rockets": ("Rockets carried", "Rocket", 999), "parasites": ("Parasites carried", "Parasite", 999),
        "flares": ("Flares carried", "Flare", 999), "decoys": ("Decoys carried", "Decoy", 999), "marines": ("Marines", "Marine", 99)}      # bought one by one; the last number is the most the page takes
EXTRA = ("Extra hardpoints (battery 0)", *(f"Extra hardpoints, {d} smaller" for d in sheets.SMALLER))      # by how many sizes smaller than the hull's own
ARMORS = ("Standard", "Hex-Grid", "Military")
TITLE = {"armor": "{} armor", "shield": "Power field {}", "hardening": "Hull hardening {}", "engine": "Engine upgrade {}", "ecm": "ECM {}", "jammer": "Jammer {}"}
LUX = 75                                               # Lux Styling, for each of the full crew
KINDS = len(sheets.SLOTS)
RATE = [95 * k for k in (.5, 1, 2, 4, 20, 50, 100)]    # what upgrades cost for each point of win chance, by class from light craft up


class Problem(Exception):
    """Something the person can fix. The message is shown as it is."""


def suffix(k): return "" if k == 1 else f"#{k}"


def tens(x): return int(math.floor(x / 10 + .5 + 1e-9)) * 10      # ROUND(x, -1) on the sheet


def blank(book, hull):
    return dict(name="", hull=hull, guns=[], extra=[0] * len(EXTRA), extras_in=1, other=0, lux=False, lance=False, notes="", source="", **dict.fromkeys((*LEVELS, *EACH), 0), **dict.fromkeys(GEAR, False))


def upgrade(book, hull, name, level=1):
    """An upgrade's row on the Upgrades tab for a hull's class, or None if that class cannot have it."""
    return book.upgrades.get((book.hulls[hull]["Class"], name, level))


def price(book, hull, name, level=1):
    r = upgrade(book, hull, name, level)
    return 0 if not r else tens(num(book.hulls[hull]["Price"]) * float(r["Share of hull price"])) if r.get("Share of hull price") else num(r["Price"])


def level_price(book, hull, f, n):
    name = LEVELS[f][1]; return n * price(book, hull, name) if f == "jammer" else price(book, hull, name, n)


def levels(book, hull, f):
    """The highest level of an upgrade that a hull can have."""
    return 3 if f == "jammer" else max((n for c, name, n in book.upgrades if (c, name) == (book.hulls[hull]["Class"], LEVELS[f][1])), default=0)


def extra_price(book, hull, extra, battery=1):
    """Extra hardpoints: the price for one or two full-size ones, or of each smaller one, with half as much again for a second."""
    small = [price(book, hull, f"Extra hardpoint, {d} smaller") for d in sheets.SMALLER]
    more = next((small[d] for d in reversed(range(len(small))) if extra[d + 1]), 0) if sum(extra) > 1 else 0
    return (price(book, hull, "Extra hardpoints", extra[0]) + sum(n * p for n, p in zip(extra[1:], small)) + tens(more / 2)) * (book.outside if battery > 1 else 1)


def gun_price(book, g): return num(book.weapons[g["weapon"]]["Price"]) * (book.outside if g["battery"] > 1 else 1)


def is_turret(book, weapon): return bool(num(book.weapons[weapon].get("Point defense bonus")))


def from_ship(book, name):
    """The design behind a ship on the list."""
    s = book.ships[name]; d = blank(book, s["Hull"])
    d.update(name=name, other=num(s.get("Other cost")), extra=[num(s.get(c)) for c in EXTRA], extras_in=num(s.get("Extras in battery"), 1), **{f: num(s.get(c)) for f, (c, *_) in {**LEVELS, **EACH}.items()}, **{f: s.get(c) == "Yes" for f, (c, _) in GEAR.items()})
    for k in sheets.SLOTS:
        if s.get(f"Weapon {k}"): d["guns"] += [dict(weapon=s[f"Weapon {k}"], battery=num(s.get("Battery" + suffix(k)))) for _ in range(num(s.get("Qty" + suffix(k)), 1))]
    note = s.get("Notes") or ""; made = re.search(rf" ?(?:Other cost includes ([^.]*)\. )?{MARK}(?: from (.*?))?\.$", note)
    if made:                                       # take apart what `row` put together
        note = note[:made.start()]; d["source"] = made[2] if made[2] in book.ships else ""; paid = made[1] or ""
        for field, (what, cost) in extras(book, d).items():
            if what in paid and d["other"] >= cost: d[field] = True; d["other"] -= cost
    elif (more := lance_extra(book, d)) and d["other"] >= more: d["lance"] = True; d["other"] -= more
    d["notes"] = note
    return d


def is_design(s): return bool(re.search(rf"{MARK}(?: from .*?)?\.$", s.get("Notes") or ""))


def lance_extra(book, d): return max((int(book.lance_extra(g["weapon"])) for g in d["guns"] if sheets.LANCE in g["weapon"]), default=0)


def extras(book, d):
    """Costs with no column of their own, which go in Other cost."""
    return {"lux": ("Lux Styling", LUX * num(book.hulls[d["hull"]].get("Full crew"))), "lance": ("Laser Lance beside other guns", lance_extra(book, d))}


def clean(book, q):
    """A design from the page, checked. What its hull has no room for, such as a third battery, is put right."""
    if not isinstance(q, dict) or q.get("hull") not in book.hulls: raise Problem("Pick a hull from the list.")
    hull = q["hull"]; d = blank(book, hull); many = len(book.batteries(book.hulls[hull]))
    def whole(v, low, high, what):
        try: n = int(v or 0)
        except (TypeError, ValueError): raise Problem(f"{what} needs a whole number.")
        if not low <= n <= high: raise Problem(f"{what} must be from {low:,} to {high:,}.")
        return n
    for f, (c, _) in LEVELS.items(): d[f] = min(whole(q.get(f), 0, 9, c), levels(book, hull, f))
    for f, (c, _, most) in EACH.items(): d[f] = whole(q.get(f), 0, most, c)
    for f, (_, n) in GEAR.items(): d[f] = bool(q.get(f)) and upgrade(book, hull, n) is not None
    d["other"] = whole(q.get("other"), -1_000_000, 100_000_000, "Other cost"); d["lux"] = bool(q.get("lux"))
    asked = q.get("extra") or []; d["extra"] = [whole(asked[k] if k < len(asked) else 0, 0, sheets.MOST_EXTRA, "Extra hardpoints") for k in range(len(EXTRA))]
    d["extra"] = [n if k == 0 or upgrade(book, hull, f"Extra hardpoint, {k} smaller") else 0 for k, n in enumerate(d["extra"])]
    if sum(d["extra"]) > sheets.MOST_EXTRA: raise Problem(f"A ship can have {sheets.MOST_EXTRA} extra hardpoints in all.")
    d["extras_in"] = min(max(1, whole(q.get("extras_in"), 0, 9, "The battery")), many or 1)
    for g in q.get("guns") or []:
        w = g.get("weapon")
        if book.weapons.get(w, {}).get("Kind") not in ("Gun", "Launcher"): raise Problem("Pick weapons from the list.")
        b = whole(g.get("battery"), 0, 9, "Battery"); d["guns"].append(dict(weapon=w, battery=0 if many < 2 else 1 if is_turret(book, w) else min(max(1, b), many)))
    if len(d["guns"]) > 100: raise Problem("A ship can have up to 100 weapons.")
    d["lance"] = bool(q.get("lance")) and lance_extra(book, d) > 0
    d["name"] = " ".join(str(q.get("name") or "").split()); d["notes"] = " ".join(str(q.get("notes") or "").split())[:500]
    d["source"] = q["source"] if q.get("source") in book.ships else ""
    return d


def groups(d):
    """The guns by weapon and battery: {(weapon, battery): how many}."""
    out = {}
    for g in d["guns"]: out[g["weapon"], g["battery"]] = out.get((g["weapon"], g["battery"]), 0) + 1
    return out


def row(book, d):
    """The design as a row of the Ships tab, with what the tab's formulas would work out."""
    s = {"Ship": d["name"], "Hull": d["hull"]}; slots = [(w, q, b) for (w, b), q in groups(d).items()]
    if len(slots) > KINDS: raise Problem(f"The Ships tab has room for {KINDS} kinds of weapon on a ship. Remove one kind, or put guns of the same kind in the same battery.")
    for k, (w, q, b) in enumerate(slots + [(None, None, None)] * (KINDS - len(slots)), 1): s[f"Weapon {k}"], s["Qty" + suffix(k)], s["Battery" + suffix(k)] = w, q, b
    paid = [(what, cost) for f, (what, cost) in extras(book, d).items() if d[f]]
    note = ("Other cost includes " + " and ".join(f"{what} ${cost:,}" for what, cost in paid) + ". " if paid else "") + MARK + (f" from {d['source']}" if d["source"] and d["source"] != d["name"] else "") + "."
    s.update({c: d[f] for f, (c, *_) in {**LEVELS, **EACH}.items()}); s.update({c: "Yes" if d[f] else "No" for f, (c, _) in GEAR.items()})
    s.update(zip(EXTRA, d["extra"])); s.update({"Extras in battery": d["extras_in"], "Other cost": d["other"] + sum(c for _, c in paid), "Notes": (d["notes"] + " " + note).strip()})
    s.update(worked_out(book, s)); return s


def worked_out(book, s):
    """The columns the Ships tab has formulas for."""
    hull = s["Hull"]; h = book.hulls[hull]; dp = num(h["DP"]); n = lambda c: num(s.get(c)); value = lambda name, level, column="Value": num((upgrade(book, hull, name, level) or {}).get(column))
    guns = [dict(weapon=s[f"Weapon {k}"], battery=n("Battery" + suffix(k)), n=n("Qty" + suffix(k))) for k in sheets.SLOTS if s.get(f"Weapon {k}")]
    r = {"Class": h["Class"], "DP": dp, "Buffer Points": int(dp * value("Hull hardening", n("Hardening level")) / 100 + .5), "Armor DR": value("Armor", n("Armor level")) if n("Armor level") else num(h["Standard DR"]),
         "PEN Def": value("Armor", n("Armor level"), "PEN Def") if n("Armor level") else num(h["Standard PEN Def"]), "Power Field": value("Power field", n("Field level")), **{f"{c} limit": num(h[f"Max {c}"]) for c in ("Move", "Off", "Def")},
         "Engine SP": num(h["Free SP"]) + value("Engine upgrade", n("Engine level")), "Missile Screen": value("Missile screen", 1) if s.get("Screen") == "Yes" else 0, "Sensor Suite": s.get("Suite"),
         "Armor": ARMORS[n("Armor level")], "Shield": f"Power field {n('Field level')}" if n("Field level") else "None", "Minor wound at": dp / 3, "Hull $": num(h["Price"]), "Weapons $": sum(g["n"] * gun_price(book, g) for g in guns),
         "Upgrades $": sum(level_price(book, hull, f, n(c)) for f, (c, _) in LEVELS.items()) + sum(price(book, hull, g) for c, g in GEAR.values() if s.get(c) == "Yes") + sum(n(c) * price(book, hull, g) for c, g, _ in EACH.values())
         + extra_price(book, hull, [n(c) for c in EXTRA], num(s.get("Extras in battery"), 1)), "Hardpoints used": "See the rules check"}
    r["Total price"] = r["Hull $"] + r["Weapons $"] + r["Upgrades $"] + n("Other cost"); return r


def options(book, hull):
    """What a hull can be fitted with, and what each choice costs."""
    h = book.hulls[hull]; size = book.size(h); up = lambda name, k: upgrade(book, hull, name, k) or {}; top = {f: range(levels(book, hull, f) + 1) for f in LEVELS}; dp = num(h["DP"])
    return dict(size=size, armor=[dict(name=ARMORS[k], price=price(book, hull, "Armor", k), dr=num(up("Armor", k).get("Value") if k else h["Standard DR"]), pen=num(up("Armor", k).get("PEN Def") if k else h["Standard PEN Def"])) for k in top["armor"]],
                shield=[dict(price=price(book, hull, "Power field", k), field=num(up("Power field", k).get("Value"))) for k in top["shield"]],
                hardening=[dict(price=price(book, hull, "Hull hardening", k), bp=int(dp * num(up("Hull hardening", k).get("Value")) / 100 + .5), share=num(up("Hull hardening", k).get("Value"))) for k in top["hardening"]],
                engine=[price(book, hull, "Engine upgrade", k) for k in top["engine"]], ecm=[price(book, hull, "ECM", k) for k in top["ecm"]], jammer=[k * price(book, hull, "Jammer") for k in top["jammer"]],
                gear={f: dict(name=c if f not in ("suite", "screen") else "Sensor Suite" if f == "suite" else "Missile Screen", price=price(book, hull, n), about=up(n, 1).get("Effect") or "", value=num(up(n, 1).get("Value"))) for f, (c, n) in GEAR.items() if up(n, 1)},
                each={f: price(book, hull, n) for f, (_, n, _) in EACH.items()}, extra=[dict(letter=book.letter(size - k), price=price(book, hull, "Extra hardpoints" if k == 0 else f"Extra hardpoint, {k} smaller")) for k in range(len(EXTRA)) if k == 0 or up(f"Extra hardpoint, {k} smaller", 1)],
                turrets=num(h.get("Point defense turrets")), batteries=len(book.batteries(h)), outside=book.outside, lux=LUX * num(h.get("Full crew")), rate=RATE[size + 1])


def mounts(book, d):
    """Which weapons sit on which hardpoints: a list of batteries, each with its hardpoints, largest first, and any weapons left over.
    Follows `Book.unmounted`: the largest weapon first, each on the smallest hardpoint that holds it, or else on joined ones."""
    hull = book.hulls[d["hull"]]; size = book.size(hull); out = []; rooms = book.batteries(hull)
    for b, room in enumerate(rooms, 1):
        points = [dict(size=k, extra=False, weapon=None, n=0, joined=False) for k, n in sorted(room.items(), reverse=True) for _ in range(n)]
        if b == min(d["extras_in"], len(rooms)): points += [dict(size=size - k, extra=True, weapon=None, n=0, joined=False) for k, n in enumerate(d["extra"]) for _ in range(n)]
        want, over = [], []
        for (w, at), q in groups(d).items():
            r = book.weapons[w]; needs = num(r.get("Hardpoints"), 1); split = num(r.get("Guns per hardpoint"), 1)
            if is_turret(book, w) or not needs or (len(rooms) > 1 and at != b): continue
            while q > 0:
                on = min(q, split); q -= on; want.append((book.size(r) + book.down(r), w, on, needs))

        def take(k, used, join=False):
            """The hardpoints for something of size k: one that is large enough, or two of the next size down joined."""
            for p in sorted((p for p in points if not p["weapon"] and id(p) not in used and (p["size"] == k if join else p["size"] >= k)), key=lambda p: (p["size"], p["extra"])): return [p]
            if k <= -1: return []
            one = take(k - 1, used, True); two = one and take(k - 1, used | {id(p) for p in one}, True); return one + two if two else []
        for k, w, n, needs in sorted(want, key=lambda x: -x[0]):
            for part in range(needs):
                got = take(k, frozenset())
                for i, p in enumerate(got): p.update(weapon=w, n=n, joined=i > 0 or part > 0)
                if not got: over.append(dict(weapon=w, n=n))
        out.append(dict(points=[dict(p, size=book.letter(p["size"])) for p in points], over=over))
    return out


def lines(book, d):
    """What the ship is made of: {part: (words, how many, cost)}."""
    hull = d["hull"]; out = {"hull": (f"{hull} hull", 1, num(book.hulls[hull]["Price"]))}; plural = lambda n, w: f"{n} {w.lower()}{'s' if n > 1 else ''}"
    for g in d["guns"]:
        w = g["weapon"]; _, n, cost = out.get("gun " + w, (w, 0, 0)); out["gun " + w] = (w, n + 1, cost + gun_price(book, g))
    if sum(d["extra"]): out["extra"] = ("Extra hardpoint" + ("s" if sum(d["extra"]) > 1 else "") + ", " + ", ".join(f"{n}{book.letter(book.size(book.hulls[hull]) - k)}" for k, n in enumerate(d["extra"]) if n) + (f", in battery {d['extras_in']}" if len(book.batteries(book.hulls[hull])) > 1 else ""), 1, extra_price(book, hull, d["extra"], d["extras_in"]))
    for f in LEVELS:
        if d[f]: out[f] = (TITLE[f].format(ARMORS[d[f]] if f == "armor" else d[f]), 1, level_price(book, hull, f, d[f]))
    named = options(book, hull)["gear"]
    for f in GEAR:
        if d[f]: out[f] = (named[f]["name"], 1, named[f]["price"])
    for f, (_, n, _) in EACH.items():
        if d[f]: out[f] = (f"{d[f]} extra fuel" if f == "fuel" else plural(d[f], n), 1, d[f] * price(book, hull, n))
    for f, (what, cost) in extras(book, d).items():
        if d[f]: out[f] = (what, 1, cost)
    if d["other"]: out["other"] = ("Other cost", 1, d["other"])
    return out


def changes(book, old, new):
    """What is different between two designs, in words, with what each difference costs."""
    a, b = lines(book, old), lines(book, new); found = []; places = lambda d: {w: sorted(g["battery"] for g in d["guns"] if g["weapon"] == w) for w in {g["weapon"] for g in d["guns"]}}
    was, now = places(old), places(new)
    for part in dict.fromkeys([*a, *b]):
        x, y = a.get(part), b.get(part); cost = (y[2] if y else 0) - (x[2] if x else 0)
        if part.startswith("gun ") and x and y and x[1] == y[1]:
            if was[x[0]] != now[x[0]] and old["hull"] == new["hull"]: found.append(dict(text=f"{x[0]} moved to another battery", cost=cost))
            elif cost: found.append(dict(text=f"{x[0]} costs differently in its battery", cost=cost))
            continue
        if x == y: continue
        if part.startswith("gun "):
            n = (y[1] if y else 0) - (x[1] if x else 0); text = f"{abs(n)} {'more' if n > 0 else 'fewer'} {(x or y)[0]}" if x and y else f"{'Added' if y else 'Removed'} {abs(n)} {(x or y)[0]}"
        elif x and y and x[0] == y[0]: text = f"{x[0]}, priced for another class of hull"
        else: text = f"{y[0]} instead of {x[0]}" if x and y else f"Added {y[0]}" if y else f"Removed {x[0]}"
        found.append(dict(text=text, cost=cost))
    return found


def hints(book, d):
    """Things worth knowing that break no rule."""
    found = []; hull = book.hulls[d["hull"]]; carried = d["missiles"] + d["rockets"] + d["parasites"]
    tubes = [w for w, _ in groups(d) if book.weapons[w]["Kind"] == "Launcher" and not num(book.weapons[w].get("Missiles per launch"))]
    kinds = {book.fires(book.weapons[w]) for w in tubes}; slow = d["missiles"] + d["parasites"]
    if kinds == {1} or (carried and not tubes and not any(book.weapons[w].get("Fires") for w in book.weapons)) or 1 in kinds:
        if tubes and not carried: found.append("The Missile Tube has nothing to fire. Set how many missiles, rockets or parasites are aboard.")
        if carried and not tubes: found.append("Missiles, rockets and parasites need a Missile Tube to fire them.")
    else:
        if sheets.E.TUBE_SLOW in kinds and not slow: found.append("The Siege Tube has nothing to fire. Set how many missiles or parasites are aboard.")
        if sheets.E.TUBE_FAST in kinds and not d["rockets"]: found.append("The Rocket Tube has nothing to fire. Set how many rockets are aboard.")
        if slow and sheets.E.TUBE_SLOW not in kinds: found.append("Missiles and parasites need a Siege Tube to fire them.")
        if d["rockets"] and sheets.E.TUBE_FAST not in kinds: found.append("Rockets need a Rocket Tube to fire them.")
    for (w, _), n in groups(d).items():
        each = num(book.weapons[w].get("Guns per hardpoint"), 1)
        if n % each and book.weapons[w]["Kind"] == "Launcher": found.append(f"A hardpoint holds {each} of the {w}, and one of its hardpoints is not full.")
        elif n % each: found.append(f"A split hardpoint holds {each} of the {w}, and one of its hardpoints is not full.")
    if d["canister"] and not d["flares"] + d["decoys"]: found.append("The Flare Canister has no flares or decoys to launch.")
    if d["marines"] > num(hull.get("Full crew")) - num(hull.get("Min crew")): found.append("There are more marines than berths left over by the smallest crew.")
    return found


# ---- the spreadsheet ---------------------------------------------------------------------
FORMULAS = ("Class", "DP", "Buffer Points", "Armor DR", "PEN Def", "Power Field", "Move limit", "Off limit", "Def limit", "Engine SP", "Missile Screen", "Sensor Suite", "Armor", "Shield", "Minor wound at", "Hull $", "Weapons $", "Upgrades $", "Total price", "Hardpoints used")
CELL = re.compile(r"<c\b([^>]*?)(?:/>|>(.*?)</c>)", re.S)


def heads(ws):
    """{column name: letter}, with repeated names numbered as `sheets.table` numbers them."""
    seen, out = {}, {}
    for c in ws[2]:
        if c.value is None: continue
        h = str(c.value).strip(); seen[h] = seen.get(h, 0) + 1; out[h + suffix(seen[h])] = c.column_letter
    return out


def order(column):
    n = 0
    for ch in column: n = n * 26 + ord(ch) - 64
    return n


def write(raw, name, s):
    """The workbook with the ship called `name` replaced by row `s`, added if it is new, or taken out if `s` is None.
    Only that row's cells change, so the formulas, notes and formatting of the rest stay as they are."""
    ws = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)["Ships"]; cols = heads(ws)
    rows = {ws.cell(r, 1).value: r for r in range(ws.max_row, 2, -1)}
    here = rows.get(name)
    if here is None:
        if s is None: return raw
        here = next((r for r in range(3, ws.max_row + 1) if not any(ws.cell(r, order(cols[c])).value not in (None, "") for c in ("Ship", "Hull"))), ws.max_row + 1)
    if s is not None:
        gone = [c for c, v in s.items() if c not in cols and v not in (None, "", "No", 0) and c not in FORMULAS]
        if gone: raise Problem(f"Your ships spreadsheet is an older one with no column for {gone[0]}. Load a newer copy, or choose “Use the original ships”.")
    values = {letter: None if s is None else s.get(c) for c, letter in cols.items() if s is None or c in s}
    with zipfile.ZipFile(io.BytesIO(raw)) as z: files = [(i, z.read(i)) for i in z.infolist()]
    parts = {i.filename: k for k, (i, _) in enumerate(files)}
    rel = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    sheet = next(e.get(rel) for e in ElementTree.fromstring(files[parts["xl/workbook.xml"]][1]).iter() if e.tag.endswith("}sheet") and e.get("name") == "Ships")
    target = next(e.get("Target") for e in ElementTree.fromstring(files[parts["xl/_rels/workbook.xml.rels"]][1]) if e.get("Id") == sheet)
    path = target.lstrip("/") if target.startswith("/") else "xl/" + target
    xml = files[parts[path]][1].decode("utf-8-sig")
    whole = re.search(rf'<row\b[^>]*?\br="{here}"[^>]*?(?:/>|>(.*?)</row>)', xml, re.S)
    if "<sheetData" not in xml or not (whole or re.search(r"<row\b", xml)): raise Problem("This spreadsheet was saved in a way the viewer cannot add to. Save it again from Excel or Google Sheets as .xlsx.")
    looks = {}                                     # a new cell looks like the same column in the first ship's row
    first = re.search(r'<row\b[^>]*?\br="3"[^>]*?>(.*?)</row>', xml, re.S)
    for a, _ in CELL.findall(first[1] if first else ""):
        style = re.search(r'\bs="(\d+)"', a)
        if style: looks[re.search(r'\br="([A-Z]+)', a)[1]] = style[1]
    cells = {re.search(r'\br="([A-Z]+)', a)[1]: (a, body) for a, body in CELL.findall(whole[1] or "" if whole else "")}
    for letter, v in values.items():
        a, body = cells.get(letter, ("", "")); style = re.search(r'\bs="(\d+)"', a); style = style[1] if style else looks.get(letter)
        f = re.search(r"<f\b[^>]*?(?:/>|>.*?</f>)", body, re.S); head = f' r="{letter}{here}"' + (f' s="{style}"' if style else "")
        if f: cells[letter] = (head + ("" if isinstance(v, (int, float)) else ' t="str"'), f"{f[0]}<v>{escape('' if v is None else str(v))}</v>")
        elif v in (None, ""): cells[letter] = (head, "")
        elif isinstance(v, (int, float)): cells[letter] = (head, f"<v>{v}</v>")
        else: cells[letter] = (head + ' t="inlineStr"', f'<is><t xml:space="preserve">{escape(str(v))}</t></is>')
    inside = "".join(f"<c{a}>{body}</c>" if body else f"<c{a}/>" for _, (a, body) in sorted(cells.items(), key=lambda x: order(x[0])))
    if whole:
        tag = re.match(r"<row\b[^>]*?(?=/?>)", whole[0])[0]; tag = re.sub(r' spans="[^"]*"', "", tag); xml = xml[:whole.start()] + f"{tag}>{inside}</row>" + xml[whole.end():]
    else: xml = xml.replace("</sheetData>", f'<row r="{here}">{inside}</row></sheetData>', 1)
    new = {path: xml.encode()}; out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for i, body in files: z.writestr(i, new.get(i.filename, body), zipfile.ZIP_DEFLATED)
    return out.getvalue()


def inputs(s): return {c: v for c, v in s.items() if c not in FORMULAS}


def to_paste(raw, s):
    """The row as text to paste into a spreadsheet: the columns up to Other cost, then the ones past the formulas."""
    cols = heads(openpyxl.load_workbook(io.BytesIO(raw), data_only=True)["Ships"]); by = {order(l): c for c, l in cols.items()}
    first = min(order(cols[c]) for c in FORMULAS if c in cols); start = order(cols["Notes"]); text = lambda a, b: "\t".join("" if (v := s.get(by.get(k))) is None or by.get(k) in FORMULAS else str(v) for k in range(a, b))
    last = max(k for k, c in by.items() if c not in FORMULAS)
    return dict(main=text(1, first), more=text(start, last + 1), column=cols["Notes"])
