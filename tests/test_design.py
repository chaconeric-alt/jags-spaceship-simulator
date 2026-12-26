"""Checks that designs cost and do what the Ships tab says, and that saving one leaves the rest of the sheet alone."""
import io, json, os, sys, threading, zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import app, design as D, shared, sheets

B = sheets.Book(app.SHIPPED)
with open(app.SHIPPED, "rb") as f: RAW = f.read()


@pytest.fixture
def a(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "OWN", str(tmp_path / "My ships.xlsx")); monkeypatch.setattr(app, "SETTINGS", str(tmp_path / "My settings.json")); monkeypatch.setattr(app, "HERE", str(tmp_path))
    return app.App()


def variant(base="Night Raid", name="Night Raid 2", **k): return {**D.from_ship(B, base), "source": base, "name": name, "notes": "", **k}


@pytest.mark.parametrize("name", B.ships)
def test_the_sheet_agrees(name):
    """The sheet's own formulas gave these values for every ship on the list."""
    s = B.ships[name]; r = D.row(B, D.clean(B, D.from_ship(B, name)))
    for c in D.FORMULAS: assert r[c] == (s[c] if isinstance(r[c], str) else pytest.approx(s[c] or 0, abs=.01)), c
    assert B.problems(name) == []


def test_weapon_classes():
    """Each class has the whole suite, scaled by the Weapon Classes tab, and no ship can mount a weapon that is too big for it."""
    for c, (times, points) in {"Sloop": (2, 2), "Clipper": (4, 2), "Galleon": (20, 2), "Cruiser": (60, 3), "Behemoth": (125, 2)}.items():
        suite = {n: w for n, w in B.weapons.items() if w["Class"] == c}; assert len(suite) == 23
        for n, w in suite.items():
            old = B.weapons[w["Based on"]]; same = ("Type", "Shots per round", "Km per -1 to hit", "To-hit bonus", "Kind", "Effect", "Max range (km)"); assert n.startswith(c)
            assert [w[k] for k in same] == [old[k] for k in same] and sheets.num(w["Damage"]) == times * sheets.num(old["Damage"]) and sheets.num(w["Hardpoints"]) == points * sheets.num(old["Hardpoints"])
        assert B.missile_size(B.weapons[f"{c} Torpedo Tube"]) == 100 * times and B.gun(f"{c} Torpedo Tube", 0, 0)[1] == 100 * times
    assert B.gun("Missile Tube", 0, 0)[1] == 100 and B.gun("Clipper Laser Lance", 0, 0)[9] == 1 and B.gun("Galleon 127mm Chain", 0, 0)[9] == 0
    fit = lambda hull, *guns, **k: B.problems("x", D.row(B, {**D.blank(B, hull), "name": "x", "guns": [dict(weapon=g, battery=0) for g in guns], **k}))
    assert "too big" in fit("Pinnace", "Sloop 40mm Chain")[0] and "too big" in fit("Clipper", "Galleon 127mm Chain")[0]
    assert fit("Clipper", "Clipper 57mm Chain", "Sloop 40mm Chain") == fit("Clipper", "20mm Chain", "Clipper 57mm Chain", "20mm Chain") == []
    assert "battery of its own" in fit("Clipper", "Clipper Laser Lance", "20mm Chain")[0] and fit("Clipper", "Clipper Laser Lance", "20mm Chain", lance=True) == []
    d = D.clean(B, {**D.blank(B, "Clipper"), "name": "x", "guns": [dict(weapon="Clipper Laser Lance", battery=0), dict(weapon="20mm Chain", battery=0)], "lance": True}); row = D.row(B, d)
    assert row["Other cost"] == B.lance_extra("Clipper Laser Lance") and B.lance_extra("Lureax Laser Lance") == 10300


def test_book_prices():
    """Prices as printed in the components book."""
    d = D.blank(B, "Pinnace"); cost = lambda **k: D.row(B, {**d, **k})["Total price"] - 10000
    assert [cost(move=n) for n in (1, 2, 3, 4)] == [5000, 7500, 10000, 15000]
    assert [cost(extra0=n) for n in (1, 2, 3)] == [6000, 18000, 42000] and [cost(extra1=n) for n in (1, 2)] == [1500, 4500]
    assert cost(armor="Hex-Grid") == 1000 and cost(shield="Generator 500", recharge=True) == 6000 and cost(nitro=2, rig=True) == 1500 and cost(lux=True) == 750
    assert cost(guns=[dict(weapon="Lureax Laser Lance", battery=0)], lance=True) == 20000 and cost(guns=[dict(weapon="12mm Chain", battery=0)] * 2) == -2000
    assert [cost(jammer=n) for n in (1, 2, 3)] == [500, 1000, 1200] and cost(stealth=True) == 1500 and cost(canister=True, decoys=3) == 1000
    assert [cost(**{f: True}) for f in ("firewall", "slick", "shielding", "drone")] == [500, 500, 500, B.gear["Search Drone"]] and cost(guns=[dict(weapon="Tractor Beam", battery=0)], parasites=3) == 2400
    assert [cost(**{f: True}) for f in ("grappler", "penetrator", "guard")] == [200, 200, 200] and cost(marines=4) == 400


def test_hardening_costs_half_the_hull():
    cost = lambda hull: D.row(B, {**D.blank(B, hull), "hardening": True})["Equipment $"]
    assert [cost(h) for h in ("Karve x2", "Pinnace", "Cargo Hauler", "Clipper", "Galleon", "Corvette")] == [1400, 5000, 6000, 20000, 100000, 0]      # the book has no price for a Corvette
    assert D.lines(B, {**D.blank(B, "Clipper"), "hardening": True})["hardening"][2] == 20000


def test_a_design_survives_the_sheet():
    d = D.clean(B, variant(name="Raid & <Run>", rig=True, nitro=2, lux=True, extra1=1, canister=True, flares=3, decoys=2, jammer=2, stealth=True, firewall=True, slick=True, shielding=True, drone=True, parasites=2, grappler=True, penetrator=True, guard=True, marines=3, guns=[dict(weapon="Plasma Maul", battery=0), dict(weapon="Missile Tube", battery=1)], missiles=4, notes="For Tuesday."))
    r = D.row(B, d); raw = D.write(RAW, d["name"], r); b = sheets.Book(io.BytesIO(raw))
    assert D.from_ship(b, d["name"]) == d and {n: s for n, s in b.ships.items() if n != d["name"]} == B.ships
    for c, v in r.items(): assert (b.ships[d["name"]][c] or 0) == pytest.approx(v or 0, abs=.01), c
    old, new = (zipfile.ZipFile(io.BytesIO(x)) for x in (RAW, raw))
    assert [n for n in old.namelist() if old.read(n) != new.read(n)] == ["xl/worksheets/sheet2.xml"]      # notes, formats and other tabs are untouched
    assert old.read("xl/worksheets/sheet2.xml").count(b"<f") == new.read("xl/worksheets/sheet2.xml").count(b"<f")
    assert sheets.Book(io.BytesIO(D.write(raw, d["name"], None))).ships == B.ships


def test_changes_and_rules(a):
    v = a.design(dict(design=variant(suite=True), base="Night Raid"))
    assert v["changes"] == [dict(text="Added Sensor Suite", cost=5000), dict(text="Removed Other cost", cost=-750)] or v["changes"] == [dict(text="Added Sensor Suite", cost=5000)]
    three = [dict(weapon="20mm Chain", battery=0)] * 3
    assert "3 hardpoints" in a.design(dict(design=variant(guns=three)))["ship"]["problems"][0]
    assert "battery 0" in a.design(dict(design=variant(guns=three, extra1=1)))["ship"]["problems"][0]
    assert a.design(dict(design=variant(guns=three, extra0=1)))["ship"]["problems"] == []


def test_save_edit_and_delete(a):
    a.save_design(dict(design=variant(suite=True))); assert app.App().book.ships["Night Raid 2"]["Sensor Suite"] == "Yes"      # still there after a restart
    a.save_design(dict(design=variant(suite=False), replaces="Night Raid 2")); assert a.book.ships["Night Raid 2"]["Sensor Suite"] == "No" and len(a.book.ships) == len(B.ships) + 1
    for q in (dict(design=variant()), dict(design=variant(name="Night Raid"), replaces="Night Raid"), dict(design=variant(name=" ")), dict(design=variant(name="=1+1"))):
        with pytest.raises(app.Problem): a.save_design(q)
    assert not a.data()["own"]; a.load(RAW); assert "Night Raid 2" in a.book.ships                      # a new sheet keeps designs
    with pytest.raises(app.Problem): a.delete_design("Night Raid")
    a.delete_design("Night Raid 2"); assert a.book.ships == B.ships


def test_compare_fights_an_unsaved_design(a):
    crew = {k: a.data()["crews"][0][k] for k in ("pilot", "gunner", "sensors", "engineer")}
    job = a.ask(dict(mode="compare", design=variant(guns=[dict(weapon="KK-Rail Loop Gun", battery=0)] * 2), base="Night Raid", against=[dict(ship="Night Raid"), dict(ship="Bubblenaut")], fights=100, crew=crew))
    assert [(r["even"], r["before"], r["after"]) for r in job["rows"]] == [(True, None, 0), (False, 1, 2)]
    _, ready, *_ = a.todo.get_nowait(); names = [x[3] for x in ready]; guns = [x[4] for x in ready]
    assert names == [["Night Raid 2", "Night Raid"], ["Night Raid", "Bubblenaut"], ["Night Raid 2", "Bubblenaut"]] and guns[0][:2] == ["KK-Rail Loop Gun"] * 2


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
