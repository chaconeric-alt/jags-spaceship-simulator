"""Ship designs: works out a design's statistics and price the way the Ships tab does, and writes it to the tab as a row."""
import io, os, re, zipfile
from xml.etree import ElementTree
from xml.sax.saxutils import escape
import openpyxl
import sheets
from sheets import num

MARK = "Designed in the viewer"            # in the Notes column, so a design is known as one wherever the sheet goes
GEAR = {"hardening": ("MIL Hardening", "MIL Hardening"), "recharge": ("Shield Recharge", "Shield Recharge Module"), "suite": ("Sensor Suite", "Sensor Suite"),
        "flywheel": ("Flywheel", "Flywheel 10"), "capacitor": ("Capacitor", "Capacitor Grid"), "stealth": ("Stealth Hull", "Stealth Hull"),
        "firewall": ("Computer Firewall", "Computer Firewall"), "slick": ("Anti-Grapple", "Anti-Grapple System"), "shielding": ("EMP Shielding", "EMP Shielding"), "drone": ("Search Drone", "Search Drone"),
        "grappler": ("Aggressive Grappler", "Aggressive Grappler"), "penetrator": ("Boarding Penetrator", "Boarding Penetrator"), "guard": ("Security System", "Security System")}      # field: (Ships column, name on the Equipment tab)
LIMITS = {"move": ("Move", "Max Move"), "off": ("Off", "Max Off"), "dfn": ("Def", "Max Def")}
LUX = 75                                               # Lux Styling, for each of the full crew
SHOWN = {"Move": "Move", "Off": "Offense", "Def": "Defense"}
COUNTS = {"bp": 10_000_000, "missiles": 999, "rockets": 999, "parasites": 999, "nitro": 99, "flares": 999, "decoys": 999, "marines": 99, "extra0": 6, "extra1": 6}
TICKS = (*GEAR, "canister", "rig", "lux", "lance")


class Problem(Exception):
    """Something the person can fix. The message is shown as it is."""


def blank(book, hull):
    return dict(name="", hull=hull, armor=next(iter(book.armors)), shield=next(iter(book.shields)), guns=[], move=0, off=0, dfn=0, ecm=0, jammer=0, other=0, notes="", source="", **dict.fromkeys(COUNTS, 0), **dict.fromkeys(TICKS, False))


def suffix(k): return "" if k == 1 else f"#{k}"


def from_ship(book, name):
    """The design behind a ship on the list."""
    s = book.ships[name]; d = blank(book, s["Hull"]); yes = lambda c: s.get(c) == "Yes"
    d.update(name=name, armor=s["Armor"], shield=s.get("Shield") or d["shield"], bp=num(s.get("Buffer Points")), missiles=num(s.get("Missiles carried")), rockets=num(s.get("Rockets carried")), parasites=num(s.get("Parasites carried")), marines=num(s.get("Marines")),
             nitro=num(s.get("Nitro charges")), ecm=num(s.get("ECM level")), jammer=num(s.get("Jammer level")), other=num(s.get("Other cost")), extra0=num(s.get("Extra hardpoints (battery 0)")), extra1=num(s.get("Extra hardpoints (battery 1)")),
             canister=yes("Flare Canister"), flares=num(s.get("Flares carried")), decoys=num(s.get("Decoys carried")), **{f: yes(c) for f, (c, _) in GEAR.items()}, **{f: num(s.get(c + " +")) for f, (c, _) in LIMITS.items()})
    for k in sheets.SLOTS:
        if s.get(f"Weapon {k}"): d["guns"] += [dict(weapon=s[f"Weapon {k}"], battery=num(s.get("Battery" + suffix(k)))) for _ in range(num(s.get("Qty" + suffix(k)), 1))]
    note = s.get("Notes") or ""; made = re.search(rf" ?(?:Other cost includes ([^.]*)\. )?{MARK}(?: from (.*?))?\.$", note)
    if made:                                       # take apart what `row` put together
        note = note[:made.start()]; d["source"] = made[2] if made[2] in book.ships else ""; paid = made[1] or ""
        for field, what in (("rig", "Nitro Rig"), ("lux", "Lux Styling"), ("lance", "Laser Lance")):
            if what in paid and d["other"] >= extras(book, d)[field][1]: d[field] = True; d["other"] -= extras(book, d)[field][1]
    elif (more := lance_extra(book, d)) and d["other"] >= more: d["lance"] = True; d["other"] -= more
    d["notes"] = note
    return d


def is_design(s): return bool(re.search(rf"{MARK}(?: from .*?)?\.$", s.get("Notes") or ""))


def lance_extra(book, d):
    return max((book.lance_extra(g["weapon"]) for g in d["guns"] if sheets.LANCE in g["weapon"]), default=0)


def extras(book, d):
    """Costs with no column of their own, which go in Other cost."""
    return {"rig": ("Nitro Rig", book.gear.get("Nitro Rig", 500)), "lux": ("Lux Styling", LUX * num(book.hulls[d["hull"]].get("Full crew"))), "lance": ("Laser Lance beside other guns", lance_extra(book, d) or sheets.LANCE_BESIDE)}


def clean(book, q):
    """A design from the page, checked."""
    if not isinstance(q, dict) or q.get("hull") not in book.hulls: raise Problem("Pick a hull from the list.")
    d = blank(book, q["hull"])
    def whole(v, low, high, what):
        try: n = int(v or 0)
        except (TypeError, ValueError): raise Problem(f"{what} needs a whole number.")
        if not low <= n <= high: raise Problem(f"{what} must be from {low:,} to {high:,}.")
        return n
    for f, options in (("armor", book.armors), ("shield", book.shields)):
        if q.get(f) not in options: raise Problem(f"Pick the {f} from the list.")
        d[f] = q[f]
    for f, (c, _) in LIMITS.items():
        d[f] = whole(q.get(f), min(book.points), max(book.points), SHOWN[c])
    if whole(q.get("ecm"), 0, 9, "ECM") not in book.ecm: raise Problem("Pick the ECM level from the list.")
    if whole(q.get("jammer"), 0, 9, "Jammer") not in book.jammer: raise Problem("Pick the jammer level from the list.")
    d["ecm"] = int(q.get("ecm") or 0); d["jammer"] = int(q.get("jammer") or 0); d["other"] = whole(q.get("other"), -1_000_000, 100_000_000, "Other cost")
    for f, top in COUNTS.items(): d[f] = whole(q.get(f), 0, top, f if f != "bp" else "Buffer Points")
    for f in TICKS: d[f] = bool(q.get(f))
    for g in q.get("guns") or []:
        if book.weapons.get(g.get("weapon"), {}).get("Kind") not in ("Gun", "Launcher"): raise Problem("Pick weapons from the list.")
        d["guns"].append(dict(weapon=g["weapon"], battery=whole(g.get("battery"), 0, 9, "Battery")))
    if len(d["guns"]) > 60: raise Problem("A ship can have up to 60 weapons.")
    d["name"] = " ".join(str(q.get("name") or "").split()); d["notes"] = " ".join(str(q.get("notes") or "").split())[:500]
    d["source"] = q["source"] if q.get("source") in book.ships else ""
    return d


def row(book, d):
    """The design as a row of the Ships tab, with what the tab's formulas would work out."""
    hull = book.hulls[d["hull"]]; s = {"Ship": d["name"], "Hull": d["hull"], "Armor": d["armor"], "Shield": d["shield"], "Buffer Points": d["bp"]}
    slots = {}
    for g in d["guns"]: slots[g["weapon"], g["battery"]] = slots.get((g["weapon"], g["battery"]), 0) + 1
    if len(slots) > 4: raise Problem("The Ships tab has room for 4 kinds of weapon on a ship. Remove one kind, or put guns of the same kind in the same battery.")
    slots = [(w, q, b) for (w, b), q in slots.items()] + [(None, None, None)] * (4 - len(slots))
    for k, (w, q, b) in enumerate(slots, 1): s[f"Weapon {k}"], s["Qty" + suffix(k)], s["Battery" + suffix(k)] = w, q, b
    paid = [(what, cost) for f, (what, cost) in extras(book, d).items() if d[f]]; yes = lambda v: "Yes" if v else "No"
    for f, (c, _) in LIMITS.items(): s[c + " +"] = d[f]
    for f, (c, _) in GEAR.items(): s[c] = yes(d[f])
    note = ("Other cost includes " + " and ".join(f"{what} ${cost:,}" for what, cost in paid) + ". " if paid else "") + MARK + (f" from {d['source']}" if d["source"] and d["source"] != d["name"] else "") + "."
    s.update({"Missiles carried": d["missiles"], "Rockets carried": d["rockets"], "Nitro charges": d["nitro"], "ECM level": d["ecm"], "Other cost": d["other"] + sum(c for _, c in paid),
              "Notes": (d["notes"] + " " + note).strip(), "Extra hardpoints (battery 0)": d["extra0"], "Extra hardpoints (battery 1)": d["extra1"], "Flare Canister": yes(d["canister"]), "Flares carried": d["flares"], "Jammer level": d["jammer"], "Decoys carried": d["decoys"], "Parasites carried": d["parasites"], "Marines": d["marines"]})
    s.update(worked_out(book, s)); return s


def worked_out(book, s):
    """The columns the Ships tab has formulas for."""
    hull = book.hulls[s["Hull"]]; armor, dr, pen = book.armors[s["Armor"]]; shield, field = book.shields[s.get("Shield") or "None"]
    guns = [(book.weapons[s[f"Weapon {k}"]], s[f"Weapon {k}"], num(s.get("Qty" + suffix(k)))) for k in sheets.SLOTS if s.get(f"Weapon {k}")]
    a, b = num(s.get("Extra hardpoints (battery 0)")), num(s.get("Extra hardpoints (battery 1)")); up = {c: num(s.get(c + " +")) for c, _ in LIMITS.values()}
    used = sum(q * num(w.get("Hardpoints"), sheets.HARDPOINTS.get(n, 1)) for w, n, q in guns); have = num(hull["Hardpoints"]) + a + b
    r = {"DP": num(hull["DP"]), "Minor wound at": num(hull["DP"]) / 3, "Armor DR": dr, "PEN Def": pen, "Power Field": field, **{f"{c} limit": num(hull[m]) + up[c] for c, m in LIMITS.values()},
         "Hull $": num(hull["Price"]), "Weapons $": sum(q * num(w["Price"]) for w, _, q in guns), "Defenses $": armor + shield, "Engines $": sum(book.points[n] for n in up.values()),
         "Equipment $": sum(gear_price(book, g, s["Hull"]) for c, g in GEAR.values() if s.get(c) == "Yes") + num(s.get("Nitro charges")) * book.gear["Nitro charge"] + book.ecm[num(s.get("ECM level"))] + book.jammer[num(s.get("Jammer level"))] + num(s.get("Marines")) * book.gear.get("Marine", 0),
         "Hardpoints used": f"{used} of {have}" + (", too many" if used > have else "")}
    r["Total price"] = sum(r[c] for c in ("Hull $", "Weapons $", "Defenses $", "Engines $", "Equipment $")) + num(s.get("Other cost")) + points_cost(book, a, b) + (s.get("Flare Canister") == "Yes") * book.gear.get("Flare Canister", 1000)
    return r


def gear_price(book, g, hull): return book.hardening(hull) if g == "MIL Hardening" else book.gear.get(g, 0)


def points_cost(book, a, b):
    return book.hard_point[0] * (2 ** a - 1) + book.hard_point[1] * (2 ** b - 1)       # each more costs double the last


def lines(book, d):
    """What the ship is made of: {part: (words, how many, cost)}."""
    out = {"hull": (f"{d['hull']} hull", 1, num(book.hulls[d["hull"]]["Price"]))}
    for g in d["guns"]:
        w = g["weapon"]; n = out.get("gun " + w, (w, 0, 0))[1] + 1; out["gun " + w] = (w, n, n * num(book.weapons[w]["Price"]))
    for f, n in (("extra0", 0), ("extra1", 1)):
        if d[f]: out[f] = (f"{d[f]} extra hardpoint{'s' if d[f] > 1 else ''}, battery {n}", 1, points_cost(book, *((d[f], 0) if n == 0 else (0, d[f]))))
    out["armor"] = (f"{d['armor']} armor", 1, book.armors[d["armor"]][0])
    out["shield"] = (f"{d['shield']} shield" if book.shields[d["shield"]][1] else "No shield", 1, book.shields[d["shield"]][0])
    for f, (c, _) in LIMITS.items():
        if d[f]: out[f] = (f"{SHOWN[c]} {d[f]:+d}".replace("-", "−"), 1, book.points[d[f]])
    for f, (c, g) in GEAR.items():
        if d[f]: out[f] = (g + (f", {d['bp']:,} Buffer Points" if f == "hardening" else ""), 1, gear_price(book, g, d["hull"]))
    if d["bp"] and not d["hardening"]: out["hardening"] = (f"{d['bp']:,} Buffer Points", 1, 0)
    if d["ecm"]: out["ecm"] = ("ECM " + "I" * d["ecm"], 1, book.ecm[d["ecm"]])
    if d["jammer"]: out["jammer"] = ("Jammer " + "I" * d["jammer"], 1, book.jammer[d["jammer"]])
    if d["nitro"]: out["nitro"] = (f"{d['nitro']} nitro charge{'s' if d['nitro'] > 1 else ''}", 1, d["nitro"] * book.gear["Nitro charge"])
    if d["marines"]: out["marines"] = (f"{d['marines']} marine{'s' if d['marines'] > 1 else ''}", 1, d["marines"] * book.gear.get("Marine", 0))
    if d["canister"]: out["canister"] = ("Flare Canister", 1, book.gear.get("Flare Canister", 1000))
    for f, (what, cost) in extras(book, d).items():
        if d[f]: out[f] = (what, 1, cost)
    if d["other"]: out["other"] = ("Other cost", 1, d["other"])
    for f in ("missiles", "rockets", "parasites", "flares", "decoys"):
        if d[f]: out[f] = (f"{d[f]} {f if d[f] > 1 else f[:-1]} aboard", 1, 0)
    return out


def batteries(d): return sorted((g["weapon"], g["battery"]) for g in d["guns"])


def changes(book, old, new):
    """What is different between two designs, in words, with what each difference costs."""
    a, b = lines(book, old), lines(book, new); found = []
    for part in dict.fromkeys([*a, *b]):
        x, y = a.get(part), b.get(part)
        if x == y: continue
        cost = (y[2] if y else 0) - (x[2] if x else 0)
        if part.startswith("gun "):
            n = (y[1] if y else 0) - (x[1] if x else 0); text = f"{abs(n)} {'more' if n > 0 else 'fewer'} {(x or y)[0]}" if x and y else f"{'Added' if y else 'Removed'} {abs(n)} {(x or y)[0]}"
        else: text = f"{y[0]} instead of {x[0]}" if x and y else f"Added {y[0]}" if y else f"Removed {x[0]}"
        found.append(dict(text=text, cost=cost))
    if not any(p.startswith("gun ") and a.get(p) != b.get(p) for p in {*a, *b}) and batteries(old) != batteries(new): found.append(dict(text="Guns moved to another battery", cost=0))
    return found


def hints(book, d):
    """Things worth knowing that break no rule."""
    found = []; kinds = {book.weapons[g["weapon"]]["Kind"] for g in d["guns"]}
    if book.hulls[d["hull"]].get("Price") is None: found.append(f"The components book gives no price for a {d['hull']}, so this price leaves out the hull{', and its MIL Hardening' if d['hardening'] else ''}.")
    if d["nitro"] and not d["rig"]: found.append("Using nitro takes a Nitro Rig ($500), which this price leaves out.")
    if d["rig"] and not d["nitro"]: found.append("The Nitro Rig does nothing without nitro charges.")
    if "Launcher" in kinds and not d["missiles"] + d["rockets"] + d["parasites"]: found.append("The Missile Tube has nothing to fire. Set how many missiles, rockets or parasites are aboard.")
    if d["missiles"] + d["rockets"] + d["parasites"] and "Launcher" not in kinds: found.append("Missiles, rockets and parasites need a Missile Tube to fire them.")
    if d["marines"] > num(book.hulls[d["hull"]].get("Full crew")) - num(book.hulls[d["hull"]].get("Min crew")): found.append("There are more marines than berths left over by the smallest crew.")
    if d["parasites"]: found.append(f"Parasites (${num(book.weapons.get('Parasite', {}).get('Price')):,}) are bought separately, so they are not in the price.")
    if d["missiles"] + d["rockets"] + d["flares"] + d["decoys"]:
        tube = next((book.weapons[g["weapon"]] for g in d["guns"] if book.weapons[g["weapon"]]["Kind"] == "Launcher"), {}); big, small = (book.weapons.get(n, {}) for n in book.ammo(tube))
        found.append(f"{'Torpedoes' if book.size(tube) else 'Missiles'} (${num(big.get('Price')):,}), rockets (${num(small.get('Price')):,}), flares ($100) and decoys (${book.gear.get('Decoy', 0):,}) are bought separately, so they are not in the price.")
    return found


# ---- the spreadsheet ---------------------------------------------------------------------
FORMULAS = ("DP", "Minor wound at", "Armor DR", "PEN Def", "Power Field", "Move limit", "Off limit", "Def limit", "Hull $", "Weapons $", "Defenses $", "Engines $", "Equipment $", "Total price", "Hardpoints used")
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
