"""Checks that designs cost and do what the Ships tab says, and that saving one leaves the rest of the sheet alone."""
import io, json, os, random, sys, threading, zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import app, design as D, shared, sheets

B = sheets.Book(app.SHIPPED)
OLD = os.path.join(os.path.dirname(app.SHIPPED), "docs", "rebalance", "Ships and Battle Setup, old rules.xlsx")
with open(app.SHIPPED, "rb") as f: RAW = f.read()


@pytest.fixture
def a(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "OWN", str(tmp_path / "My ships.xlsx")); monkeypatch.setattr(app, "SETTINGS", str(tmp_path / "My settings.json")); monkeypatch.setattr(app, "HERE", str(tmp_path))
    return app.App()


def variant(base="Stock Pinnace", name="Pinnace 2", **k): return {**D.from_ship(B, base), "source": base, "name": name, "notes": "", **k}
def guns(*what): return [dict(weapon=w, battery=b) for w, b, n in what for _ in range(n)]
def cost(hull, **k): return D.row(B, D.clean(B, {**D.blank(B, hull), "name": "x", **k}))["Total price"] - sheets.num(B.hulls[hull]["Price"])


@pytest.mark.parametrize("name", B.ships)
def test_the_sheet_agrees(name):
    """The sheet's own formulas gave these values for every ship on the list."""
    s = B.ships[name]; d = D.from_ship(B, name); r = D.row(B, D.clean(B, d))
    for c in D.FORMULAS: assert r[c] == (s[c] if isinstance(r[c], str) else pytest.approx(s[c] or 0, abs=.01)), c
    assert D.clean(B, d) == d and B.problems(name) == []


def test_prices_by_class():
    """Prices as printed in the Ship Construction Rules."""
    assert [cost(h, armor=2) for h in ("Drekar", "Pinnace", "Schooner", "Clipper", "Galleon", "Cruiser", "Behemoth")] == [1350, 2700, 7300, 14600, 73000, 182000, 364500]
    assert [cost("Pinnace", hardening=n) for n in (1, 2, 3)] == [1200, 2500, 3900] and [cost("Clipper", hardening=n) for n in (1, 2, 3)] == [8640, 18360, 28620]      # a share of the hull's price
    assert [cost("Pinnace", engine=n) for n in (1, 2, 3)] == [950, 2000, 3150] and [cost("Pinnace", jammer=n) for n in (1, 2, 3)] == [50, 100, 150] and [cost("Galleon", ecm=n) for n in (1, 2, 3)] == [12150, 27000, 43000]
    assert cost("Galleon", missiles=2, rockets=1, decoys=3, flares=1, marines=4) == 1200 + 240 + 4500 + 2000 + 400 and cost("Pinnace", lux=True, other=5) == 755
    assert cost("Pinnace", screen=True) == 0 and cost("Schooner", screen=True) == 800                  # only from Sloop class up


def test_extra_hardpoints():
    assert [cost("Pinnace", extra=x) for x in ([1], [2], [0, 1], [0, 2], [1, 1])] == [1300, 3200, 850, 2130, 2580] and [cost("Galleon", extra=x) for x in ([1], [2], [0, 0, 1], [0, 1, 0, 1])] == [26000, 64000, 6500, 16250]
    assert cost("Galleon", extra=[1], extras_in=2) == 13000 and cost("Pinnace", extra=[0, 0, 1]) == 0   # nothing is two sizes smaller than a Pinnace's
    with pytest.raises(D.Problem): D.clean(B, {**D.blank(B, "Clipper"), "extra": [2, 1]})


def test_batteries_and_split_guns():
    full = [("Autocannon E", 1, 3), ("Autocannon D", 2, 4), ("Autocannon C", 3, 4)]
    assert cost("Galleon", guns=guns(*full)) == 54000 and cost("Galleon", guns=guns(("Point Defense Turret", 3, 2))) == 800      # half price outside battery 1, but not for turrets
    assert cost("Schooner", guns=guns(("Autocannon A (split)", 0, 3))) == cost("Schooner", guns=guns(("Autocannon C", 0, 1))) == 3000
    d = D.clean(B, {**D.blank(B, "Clipper"), "guns": guns(("Autocannon B", 3, 2))}); assert {g["battery"] for g in d["guns"]} == {0}      # a Clipper has one battery
    d = D.clean(B, {**d, "hull": "Cruiser"}); assert {g["battery"] for g in d["guns"]} == {1}
    assert sheets.num(D.row(B, variant("Stock Galleon", extra=[1, 0, 0, 0], extras_in=3))["Extras in battery"]) == 3


def test_where_the_guns_sit():
    at = lambda hull, *what, **k: [[(p["size"], p["weapon"], p["n"], p["joined"]) for p in b["points"]] for b in D.mounts(B, D.clean(B, {**D.blank(B, hull), "guns": guns(*what), **k}))]
    assert at("Schooner", ("Autocannon A (split)", 0, 3), ("Laser B", 0, 1)) == [[("C", "Autocannon A (split)", 3, False), ("B", "Laser B", 1, False), ("B", None, 0, False)]]
    assert at("Schooner", ("Autocannon C", 0, 2)) == [[("C", "Autocannon C", 1, False), ("B", "Autocannon C", 1, False), ("B", "Autocannon C", 1, True)]]      # two joined
    assert at("Pinnace", ("Spinal Rail Cannon B", 0, 1), ("Knife Laser B", 0, 1), extra=[0, 1]) == [[("B", "Spinal Rail Cannon B", 1, False), ("B", "Spinal Rail Cannon B", 1, True), ("A", None, 0, False)]]
    assert [len(b) for b in at("Galleon", extra=[2], extras_in=2)] == [3, 6, 4]


def test_mounts_agree_with_the_rules_check():
    rng = random.Random(3); hulls = list(B.hulls); arms = [w for w, r in B.weapons.items() if r["Kind"] != "Ammo"]
    for _ in range(400):
        hull = rng.choice(hulls); fit = [w for w in arms if B.size(B.weapons[w]) <= B.size(B.hulls[hull])]
        d = D.clean(B, {**D.blank(B, hull), "name": "x", "guns": guns(*((rng.choice(fit), rng.randint(1, 3), rng.randint(1, 3)) for _ in range(rng.randint(1, 6)))), "extra": rng.choice([[0], [1], [2], [1, 1], [0, 0, 1, 1]]), "extras_in": rng.randint(1, 3)})
        said = sum(int(p.split()[0]) for p in B.problems("x", D.row(B, d)) if "no hardpoint. Each" in p); assert said == sum(len(b["over"]) for b in D.mounts(B, d)), d


def test_a_design_survives_the_sheet():
    d = D.clean(B, variant("Stock Galleon", name="Raid & <Run>", nitro=2, fuel=3, lux=True, extra=[1, 0, 0, 1], extras_in=2, flares=3, decoys=2, jammer=2, armor=1, shield=2, hardening=3, engine=1, ecm=2, **dict.fromkeys(set(D.GEAR), True), parasites=2, marines=3, rockets=1, missiles=4,
                               guns=guns(("Plasma maul E", 1, 2), ("Missile Tube D", 2, 1), ("Autocannon C (split)", 1, 3), ("Point Defense Turret", 1, 5)), other=7, notes="For Tuesday."))
    r = D.row(B, d); raw = D.write(RAW, d["name"], r); b = sheets.Book(io.BytesIO(raw))
    assert D.from_ship(b, d["name"]) == d and {n: s for n, s in b.ships.items() if n != d["name"]} == B.ships
    for c, v in r.items(): assert (b.ships[d["name"]][c] or 0) == pytest.approx(v or 0, abs=.01), c
    old, new = (zipfile.ZipFile(io.BytesIO(x)) for x in (RAW, raw))
    assert [n for n in old.namelist() if old.read(n) != new.read(n)] == ["xl/worksheets/sheet2.xml"]      # notes, formats and other tabs are untouched
    assert old.read("xl/worksheets/sheet2.xml").count(b"<f") == new.read("xl/worksheets/sheet2.xml").count(b"<f")
    assert sheets.Book(io.BytesIO(D.write(raw, d["name"], None))).ships == B.ships


def test_changes_and_rules(a):
    v = a.design(dict(design=variant(suite=True, armor=1), base="Stock Pinnace"))
    assert v["changes"] == [dict(text="Added Hex-Grid armor", cost=1300), dict(text="Added Sensor Suite", cost=950)] and v["next"] == [1300, 850, 0, 0]
    v = a.design(dict(design=variant("Stock Galleon", guns=guns(("Autocannon E", 1, 3), ("Autocannon D", 1, 4), ("Autocannon C", 3, 4))), base="Stock Galleon")); assert v["changes"] == [dict(text="Autocannon D moved to another battery", cost=12000)] and "battery 1" in v["ship"]["problems"][0]
    three = guns(("Autocannon B", 0, 3)); assert "no hardpoint" in a.design(dict(design=variant(guns=three)))["ship"]["problems"][0] and a.design(dict(design=variant(guns=three, extra=[1])))["ship"]["problems"] == []
    lance = guns(("Laser Lance B", 0, 1), ("Autocannon B", 0, 1)); v = a.design(dict(design=variant(guns=lance))); assert "battery of its own" in v["ship"]["problems"][0]
    v = a.design(dict(design=variant(guns=lance, lance=True))); assert v["ship"]["problems"] == [] and dict(text="Laser Lance beside other guns", cost=4700) in v["items"]


def test_old_designs_are_set_aside(a, tmp_path):
    """A list with the old rules, holding a design, gives way to the new one."""
    old = app.sheets.Book(OLD)
    with open(OLD, "rb") as f: raw = D.write(f.read(), "My Raider", {**old.ships["Proxima Raider"], "Ship": "My Raider", "Notes": "Designed in the viewer."})
    a.load(raw); assert "My Raider" in a.book.ships and a.data()["parts"] is None and a.data()["own"]
    a.reset(); assert set(a.book.ships) == set(B.ships) and "My Raider was designed under the old ones" in a.said
    assert "My Raider" in sheets.Book(str(tmp_path / "My ships (old rules).xlsx")).ships


def test_save_edit_and_delete(a):
    a.save_design(dict(design=variant(suite=True))); assert app.App().book.ships["Pinnace 2"]["Suite"] == "Yes"      # still there after a restart
    a.save_design(dict(design=variant(suite=False), replaces="Pinnace 2")); assert a.book.ships["Pinnace 2"]["Suite"] == "No" and len(a.book.ships) == len(B.ships) + 1
    for q in (dict(design=variant()), dict(design=variant(name="Stock Pinnace"), replaces="Stock Pinnace"), dict(design=variant(name=" ")), dict(design=variant(name="=1+1"))):
        with pytest.raises(app.Problem): a.save_design(q)
    assert not a.data()["own"]; a.load(RAW); assert "Pinnace 2" in a.book.ships                      # a new sheet keeps designs
    with pytest.raises(app.Problem): a.delete_design("Stock Pinnace")
    a.delete_design("Pinnace 2"); assert a.book.ships == B.ships


def test_compare_fights_an_unsaved_design(a):
    crew = {k: a.data()["crews"][0][k] for k in ("pilot", "gunner", "sensors", "engineer")}
    job = a.ask(dict(mode="compare", design=variant(guns=[dict(weapon="Rail gun B", battery=0)] * 2), base="Stock Pinnace", against=[dict(ship="Stock Pinnace"), dict(ship="Stock Drekar")], fights=100, crew=crew))
    assert [(r["even"], r["before"], r["after"]) for r in job["rows"]] == [(True, None, 0), (False, 1, 2)]
    _, ready, *_ = a.todo.get_nowait(); names = [x[3] for x in ready]; guns = [x[4] for x in ready]
    assert names == [["Pinnace 2", "Stock Pinnace"], ["Stock Pinnace", "Stock Drekar"], ["Pinnace 2", "Stock Drekar"]] and guns[0][:2] == ["Rail gun B"] * 2


class Sheet(BaseHTTPRequestHandler):
    """Stands in for the web app: keeps the workbook, and answers the way Google does, by sending the caller on to another address."""
    raw = RAW; answer = b""; closed = False
    def log_message(self, *x): pass
    def do_GET(self):
        if self.path == "/echo": self.send_response(200); self.end_headers(); self.wfile.write(self.answer); return
        self.reply({})
    def do_POST(self): self.reply(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
    def reply(self, q):
        if Sheet.closed: Sheet.answer = b"<html>Sign in</html>"
        else:
            import openpyxl
            if q.get("action") == "save": Sheet.raw = D.write(Sheet.raw, q["name"], {**q["values"], **D.worked_out(B, q["values"])})
            if q.get("action") == "delete": Sheet.raw = D.write(Sheet.raw, q["name"], None)
            wb = openpyxl.load_workbook(io.BytesIO(Sheet.raw), data_only=True)
            Sheet.answer = json.dumps(dict(url="https://docs.google.com/spreadsheets/d/" + "A" * 30 + "/edit", tabs={w.title: [["" if v is None else v for v in r] for r in w.iter_rows(values_only=True)] for w in wb})).encode()
        self.send_response(302); self.send_header("Location", "/echo"); self.end_headers()


def test_shared_list(a, monkeypatch):
    server = HTTPServer(("127.0.0.1", 0), Sheet); threading.Thread(target=server.serve_forever, daemon=True).start(); link = f"http://127.0.0.1:{server.server_port}/exec"
    monkeypatch.setattr(shared, "kind", lambda x: "app")
    a.save_design(dict(design=variant(name="Mine"))); a.connect(link); assert a.book.ships["Mine"] and a.data()["shared"]["saves"]
    assert [s["name"] for s in a.data()["ships"] if s["local"]] == ["Mine"]                             # not shared yet
    a.save_design(dict(design=variant(name="Ours", suite=True))); other = sheets.Book(io.BytesIO(Sheet.raw)); assert "Ours" in other.ships and "Mine" not in other.ships
    a.save_design(dict(design=variant(name="Mine"), replaces="Mine")); assert "Mine" in sheets.Book(io.BytesIO(Sheet.raw)).ships and not any(s["local"] for s in a.data()["ships"])
    Sheet.raw = D.write(Sheet.raw, "Ours", None); a.refresh(); assert "Ours" not in a.book.ships           # someone else deleted it
    Sheet.closed = True; note = a.save_design(dict(design=variant(name="Offline"))); assert "this computer only" in note and "Offline" in a.book.ships
    with pytest.raises(app.Problem): a.refresh()
    Sheet.closed = False; a.refresh(); assert "Offline" in a.book.ships; server.shutdown()


def test_links():
    assert shared.kind("https://script.google.com/macros/s/abc/exec") == "app" and shared.kind("https://docs.google.com/spreadsheets/d/" + "a" * 30 + "/edit#gid=0") == "sheet"
    for bad in ("", "http://script.google.com/macros/s/abc/exec", "https://example.com/exec", "file:///etc/passwd", "https://script.google.com.example.com/exec"):
        with pytest.raises(app.Problem): shared.kind(bad)
