"""Turns the engine's log of one fight into steps a person can read.

Each step has a round, a phase, a headline, the rolls behind it (dice, every modifier, what was
needed) and how things stood afterwards. The app shows them one at a time or as a full log.
"""
import numpy as np
import engine as E
from tactics import CAPTAIN, ENGINEER, JOBS, POSTURE

PHASES = ("Pre-round", "Initiative", "Maneuver", "Fire", "Result")
NAMES = list(E.EVENTS)
COLUMNS = {k: v.split() for k, v in E.EVENTS.items()}
MOOD = ("The fight is even", "The enemy is disrupted", "This ship is disrupted")
LEVELS = ("None", "Beginner", "Professional", "Expert", "Master")
SIZE = ("less than a third of its DP", "a third of its DP or more", "its full DP or more", "twice its DP or more")
CONDITION = ("undamaged or nearly so", "Light Structural Damage", "Major Structural Damage", "Critical Structural Damage")
ROW = ("none", "Light", "Major", "Critical")
EFFECT = {0: "no effect", 4: "Shaken", 8: "Service Interruption", 16: "System Failure (minor)", 20: "System Failure (major)",
          28: "System Failure (critical)", 56: "System Failure (catastrophic)"}


def ticks(n):
    return f"{n} tick{'' if n == 1 else 's'}"


def dist(km):
    return f"{km:,} km"


def roll(name, dice, mods, need=10):
    """A 4d6-4 roll. Modifiers of zero are left out, except the first, which is the skill."""
    mods = [[k, int(v)] for i, (k, v) in enumerate(mods) if v or i == 0]
    total = int(dice) + sum(v for _, v in mods)
    return dict(name=name, dice=int(dice), mods=mods, total=total, need=need, by=total - need, ok=total >= need)


def eased(raw, after, level):
    """The line that shows what a crew member's level did to the penalties."""
    if after == raw: return []
    return [(f"Level {level} {'doubles penalties' if level <= 1 else 'ignores part of the penalties'}", after - raw)]


def eased_by(penalty, level):
    return int(E.eased(penalty, level))


class Story:
    def __init__(self, S, W, G, names, guns):
        self.S, self.W, self.G, self.names = S, W, G, names
        self.gun_name = guns
        first = {}
        self.number = []                       # which gun of its own ship each one is
        for w in range(len(W)):
            i = int(W[w, E.W_SHIP]); first[i] = first.get(i, 0) + 1; self.number.append(first[i])
        self.electronic = bool(S[:, [E.SUITE, E.ECM, E.JAMMER, E.STEALTH, E.DECOYS, E.CAPT_LV]].any())

    def gun(self, w):
        return "Missile" if w < 0 else f"Gunner {self.number[w]} ({self.gun_name[w]})"

    def tell(self, seed, plans):
        """Runs one fight and returns its result, rounds and steps."""
        size = 20000
        while True:
            log = E.new_log(size); out = np.zeros((len(self.S), len(E.OUT)), np.int64)
            res, rounds, n, how = E.fight(seed, self.S, self.W, plans, self.G, out, log)
            if n < size: break
            size *= 4
        self.steps = []; self.problems = []; self.missiles = {}
        self.ships = [dict(pos=0, lost=0, bp=0, field=0, dis=0, state=0, decoy=0) for _ in self.names]
        rows = [(int(r[0]), NAMES[r[1]], dict(zip(COLUMNS[NAMES[r[1]]], (int(x) for x in r[2:])))) for r in log[:n]]
        i = 0; self.round = 0; self.order = []
        while i < len(rows):
            r, kind, _ = rows[i]
            j = i + 1
            if kind in ("state", "initiative", "bid", "tick", "missile"):    # these read best together
                while j < len(rows) and rows[j][:2] == (r, kind) and (kind != "tick" or rows[j][2]["turn"] == rows[i][2]["turn"]): j += 1
            if kind == "missile" and any(q[2]["result"] in (E.M_HIT, E.M_BLAST) for q in rows[i:j]):
                j = i + 1                       # a detonation is told on its own, followed by its damage
            self.round = r
            group = [q[2] for q in rows[i:j]]
            getattr(self, "on_" + kind)(group if kind in ("state", "initiative", "bid", "tick", "missile") else group[0])
            i = j
        words = {0: f"No result: the {self.G[E.G_MAX]}-round limit was reached", 1: "Side A wins", 2: "Side B wins",
                 3: "The ships part by agreement" if how == E.BY_AGREEMENT else "One side broke off and got away", 4: "Both sides are knocked out"}[res]
        self.add(4, "result", None, f"{words} after {rounds} round{'' if rounds == 1 else 's'}")
        return dict(result=int(res), rounds=int(rounds), steps=self.steps, problems=self.problems)

    def add(self, phase, kind, ship, head, rolls=(), lines=(), tone=""):
        self.steps.append(dict(r=self.round, p=phase, k=kind, s=ship, h=head, rolls=list(rolls), lines=list(lines), tone=tone,
                               ships=[dict(s) for s in self.ships], missiles=[dict(m) for m in self.missiles.values()]))

    # ---- pre-round -----------------------------------------------------------
    def on_state(self, rows):
        now = [dict(pos=e["pos"], lost=e["dp_lost"], bp=e["bp"], field=e["field"], dis=e["dis"], state=e["state"], decoy=e["decoy"]) for e in rows]
        if self.steps and now != self.ships:   # the steps so far should add up to what the engine holds
            self.problems.append(f"Round {self.round}: the steps give {self.ships}, the engine has {now}")
        done = self.steps and self.steps[-1]["r"] == self.round
        self.ships = now
        if done: return                        # the closing snapshot, only used for the check above
        lines = []
        for i, e in enumerate(rows):
            if e["state"]: continue
            foes = [abs(e["pos"] - q["pos"]) for j, q in enumerate(rows) if q["state"] == 0 and self.S[j, E.SIDE] != self.S[i, E.SIDE]]
            t = f"{self.names[i]}: nearest enemy {ticks(min(foes))} away" if foes else f"{self.names[i]}: no enemy left"
            if e["dp_lost"]: t += f", {e['dp_lost']:,} of {self.S[i, E.DP]:,} DP lost"
            if e["dis"]: t += f", disruption {e['dis']}"
            if e["far"]: t += f", {e['far']} of 3 rounds at 10 ticks or more"
            if e["running"]: t += ", running"
            if e["decoy"]: t += ", a decoy beside it"
            lines.append(t)
        self.add(0, "round", None, f"Round {self.round} begins", lines=lines)

    def on_escape(self, e):
        self.ships[e["ship"]]["state"] = 2
        self.add(0, "escape", e["ship"], f"{self.names[e['ship']]} has stayed 10 ticks clear for 3 rounds and escapes", tone="end")

    def on_part(self, e):
        for s in self.ships:
            if s["state"] == 0: s["state"] = 2
        self.add(0, "part", None, "Nobody left wants to fight, so the ships part by agreement", tone="end")

    def on_fuel(self, e):
        self.add(0, "fuel", e["ship"], f"{self.names[e['ship']]} has used another burn of fuel", lines=["Every 10 rounds of combat cost one."], tone="quiet")

    def on_situation(self, e):
        s = e["situation"]; lines = [MOOD[s % 3] + "."]
        if s // 3 % 2: lines.append("Its slow weapons are recharging.")
        if s >= 6: lines.append("The enemy's slow weapons are recharging.")
        self.add(0, "situation", e["ship"], f"{self.names[e['ship']]} targets {self.names[e['target']]}, {ticks(e['distance'])} away", lines=lines)

    # ---- initiative ----------------------------------------------------------
    def on_captain(self, e):
        r = roll("Tactics", e["dice"], [("Skill", e["bonus"])]); who = CAPTAIN[e["helps"]]
        self.add(1, "captain", e["ship"], f"{self.names[e['ship']]}'s captain " + (f"lends {e['margin']} to the {who}" if e["margin"] > 0 else "has nothing to lend this round"), [r],
                 ["The Tactics roll's success points go to one crew roll. Disruption does not affect it."], "good" if e["margin"] > 0 else "bad")

    def on_assistant(self, e):
        i = e["ship"]; n = self.names[i]; r = roll("Engineering", e["dice"], [("Skill", e["bonus"])]); lv = int(self.S[i, E.ASST_LV])
        if e["order"] >= 0:
            head = f"{n}'s assistant engineer " + (f"adds {lv} success points" if r["ok"] else "is no help"); lines = ["An assistant who makes the roll adds their level to the engineer's success points."]
        else:
            self.ships[i]["dis"] = e["dis"]; lines = ["An assistant who makes the roll repairs disruption equal to their level."]
            head = f"{n}'s assistant engineer " + (f"repairs {e['repaired']} disruption, {e['dis']} left" if r["ok"] else "fails to repair any disruption")
        self.add(1, "assistant", i, head, [r], lines, "good" if r["ok"] else "bad")

    def on_run(self, e):
        self.add(1, "run", e["ship"], f"{self.names[e['ship']]} breaks off and runs", lines=[f"It has lost {e['dp_lost']:,} DP."], tone="bad")

    def on_engineer(self, e):
        i = e["ship"]; n = self.names[i]; order = ENGINEER[e["order"]]; ship = self.ships[i]
        if e["dice"] < 0:
            self.add(1, "engineer", i, f"{n} has no engineer", lines=[f"Disruption stays at {ship['dis']}."] if ship["dis"] else []); return
        level = int(self.S[i, E.ENG_LV]); hurt = 0 if e["repairing"] else -e["before"]
        r = [roll("Engineering", e["dice"], [("Skill", e["bonus"]), ("Disruption", hurt)] + eased(hurt, e["eased"], level) + [("Captain", e["lent"])])]; ok = e["margin"] >= 0; lines = []
        if r[0]["by"] != e["margin"]: self.problems.append(f"Round {self.round}: the engineering roll gives {r[0]['by']}, the engine has {e['margin']}")
        if e["repairing"]:
            ship["dis"] = e["dis"]
            head = f"{n}'s engineer repairs {e['fixed']} disruption, {e['dis']} left" if e["fixed"] else f"{n}'s engineer fails to repair any disruption"
            rate = int(self.G[E.G_DC]) * 3 if level >= 4 else int(self.G[E.G_DC]) + (3 if level == 3 else 0)
            lines.append(f"Damage Control rating {rate}: each success point up to {rate} repairs 1, and each 2 after that repair 1. Disruption does not affect this roll.")
        elif e["order"] == E.E_NONE:
            head = f"{n}'s engineer stands by"; r = []
        elif not ok:
            head = f"{n}'s engineer fails to {self.verb(e['order'])}"
        elif e["order"] == E.E_BOOST:
            head = f"{n}'s engineer boosts the engines: +{e['gained']} movement"; lines.append(f"A boost adds the engineer's level ({level}).")
        elif e["order"] == E.E_BURN:
            head = f"{n} is in a Hard Burn: +8 movement"
        elif e["order"] == E.E_FLY and self.S[i, E.FLYWHEEL]:
            head = f"{n}'s flywheel holds {e['fly']} points" + (f": +{e['gained']} movement" if e["gained"] else "")
            lines.append(f"It needs 10 points to start, then gives the engineer's level + 2 ({level + 2}). That doubles after 15 more points, and again after 20 more.")
        elif e["order"] == E.E_SHIELD and self.S[i, E.RECHARGE]:
            head = f"{n}'s engineer raises the power field to {e['field']:,}"
        elif e["order"] == E.E_WEAPON and self.S[i, E.CAPACITOR]:
            head = f"{n}'s engineer charges the energy weapons: +{e['charge'] * 10}% damage"
        else:
            head = f"{n} has no equipment for \"{order}\", so nothing happens"
        ship["field"] = e["field"]
        if e["burn"] and e["order"] == E.E_BURN: lines.append(f"The burn lasts {ticks(e['burn']).replace('tick', 'round')} including this one.")
        self.add(1, "engineer", i, head, r, lines, "good" if ok and r else "bad" if r else "")

    @staticmethod
    def verb(order):
        return {E.E_BOOST: "boost the engines", E.E_BURN: "start a Hard Burn", E.E_FLY: "charge the flywheel", E.E_SHIELD: "recharge the power field",
                E.E_WEAPON: "charge the weapons"}.get(order, "help")

    def on_pilot(self, e):
        i = e["ship"]; lv = int(self.S[i, E.PILOT_LV]); total = e["pilot_sp"] + e["move_sp"]
        r = roll("Pilot", e["dice"], [("Skill", e["bonus"]), ("Disruption", -e["dis"])] + eased(-e["dis"], e["eased"], lv) + [("Captain", e["lent"])])
        lines = [f"With {e['move_sp']} for movement only{' (Hard Burn +8 included)' if e['burning'] else ''}, that makes {total}."] if e["move_sp"] else []
        lines += [f"REA left for {e['dodges']} dodge{'' if e['dodges'] == 1 else 's'} this round."]
        self.add(1, "pilot", i, f"{self.names[i]}'s pilot makes {e['pilot_sp']} success point{'' if e['pilot_sp'] == 1 else 's'}", [r], lines, "good" if r["ok"] else "bad")

    def on_sensors(self, e):
        if not self.electronic: return          # the roll changes nothing unless a ship has electronics
        i = e["ship"]
        S = self.S; jobs = e["jobs"]; penalty = -e["dis"] - e["jam"]; lines = []
        r = roll("Sensor operations", e["dice"], [("Skill", e["bonus"]), ("Disruption", -e["dis"]), ("Enemy jammer", -e["jam"])] + eased(penalty, e["eased"], int(S[i, E.SENS_LV])) + [("Captain", e["lent"])])
        if r["by"] != e["margin"]: self.problems.append(f"Round {self.round}: the sensor roll gives {r['by']}, the engine has {e['margin']}")
        idle = [n for (j, n), c in zip(JOBS, (E.SUITE, E.ECM, E.JAMMER)) if S[i, c] and not jobs & j]
        if jobs & E.J_SUITE: lines.append(f"Sensor Suite {'cuts range penalties by ' + str(self.S[i, E.SENS_LV]) if r['ok'] else 'gives nothing'} this round.")
        if jobs & E.J_ECM: lines.append(f"ECM {'gives -' + str(self.S[i, E.ECM]) + ' to any enemy whose sensor roll is lower' if r['ok'] else 'does nothing'} this round.")
        if jobs & E.J_JAM: lines.append(f"The jammer {'takes ' + str(S[i, E.JAMMER] * self.G[E.G_JAM]) + ' from every enemy sensor roll this round' if e['dice'] + e['bonus'] + eased_by(-e['dis'], int(S[i, E.SENS_LV])) + e['lent'] >= 10 else 'does nothing this round'}.")
        if jobs & E.J_DECOY:
            if r["ok"]: self.ships[i]["decoy"] = 1
            lines.append((f"A decoy flies beside the ship. An enemy whose sensor roll is made by less than {e['margin']} may shoot at it instead." if r["ok"] else "A decoy is launched, but it fools nobody.") + f" {e['decoys']} left.")
        if any(S[j, E.STEALTH] and S[j, E.SIDE] != S[i, E.SIDE] and self.ships[j]["state"] == 0 for j in range(len(S))):
            need = int(self.G[E.G_LOCK]); lines.append(f"The roll must be made by {need} to lock on to a stealth hull, and it {'does' if e['margin'] >= need else 'does not'}.")
        if jobs: lines.append("Each job costs 5 REA." + (f" No REA is spent on the {' or the '.join(idle)}." if idle else ""))
        self.add(1, "sensors", i, f"{self.names[i]}'s sensor operator {'makes' if r['ok'] else 'fails'} the roll", [r], lines, "good" if r["ok"] else "bad")

    def on_nitro(self, e):
        self.add(1, "nitro", e["ship"], f"{self.names[e['ship']]} uses a nitro charge: +4 movement, {e['left']} left")

    def on_initiative(self, rows):
        rs = [roll(f"{self.names[e['ship']]}, {self.gun(e['gun'])}", e["dice"], [("Initiative", e["bonus"])]) for e in rows]
        rs.sort(key=lambda r: -r["total"])
        for q in rs: q["need"] = None           # only the order matters
        self.add(1, "initiative", None, "Gunners roll initiative", rs, ["Highest fires first. Ties are broken at random."])

    # ---- maneuver ------------------------------------------------------------
    def on_missile(self, rows):
        lines = []; bad = near = False
        for e in rows:
            t = self.names[e["target"]]; a = f"{self.names[e['shooter']]}'s missile"; m = self.missiles.get(e["slot"])
            if e["result"] == E.M_CLOSER: lines.append(f"{a} closes on {t}: {ticks(e['distance'])} to go, fuel for {e['fuel']} more rounds.")
            elif e["result"] == E.M_ARRIVED: lines.append(f"{a} reaches {t}. It goes off next round unless shot down or evaded.")
            elif e["result"] == E.M_EVADED: lines.append(f"{t} evades {a} (its Defense {e['defense']} against {e['offense']}). It comes around again.")
            elif e["result"] == E.M_SPENT: lines.append(f"{a} runs out of fuel.")
            elif e["result"] == E.M_BLAST: lines.append("It never got a direct hit, but it was close enough for the blast to reach."); near = True
            elif e["result"] == E.M_FOOLED: lines.append(f"{a} goes for {t}'s decoy and destroys it."); self.ships[e["target"]]["decoy"] = 0
            else: lines.append(f"The missile's Offense is {e['offense']} against Defense {e['defense']}, so it gets to 0 km."); bad = True
            if e["result"] in (E.M_SPENT, E.M_BLAST, E.M_HIT, E.M_FOOLED): self.missiles.pop(e["slot"], None)
            elif m: m["d"] = e["distance"]
        head = f"{self.names[rows[0]['shooter']]}'s missile hits {self.names[rows[0]['target']]}" if bad else f"{self.names[rows[0]['shooter']]}'s missile runs out of fuel and explodes near {self.names[rows[0]['target']]}" if near else "Missiles in flight"
        self.add(2, "missile", None, head, lines=lines, tone="bad" if bad or near else "")

    def on_bid(self, rows):
        self.order = [e["ship"] for e in rows]; lines = []
        for e in rows:
            want = "wants to get as far away as it can" if e["want"] >= 30 else f"wants {ticks(e['want'])}"
            keep = f", keeping {e['reserve']} back" if e["reserve"] else ""
            lines.append(f"{self.names[e['ship']]}: {e['total']} success points{keep}. It is {ticks(e['distance'])} from {self.names[e['target']]} and {want}.")
        self.add(2, "bid", None, "Bidding order: " + ", then ".join(self.names[i] for i in self.order), lines=lines + ["The lowest total moves first."])

    def on_tick(self, rows):
        lines = []
        for e in rows:
            i = e["ship"]; self.ships[i]["pos"] = e["end"]; t = self.ships[e["target"]]["pos"]
            way = "closes" if abs(e["end"] - t) < abs(e["start"] - t) else "opens"
            over = f", past its Move limit of {self.S[i, E.MOVE]}" if e["cost"] == 2 else ""
            lines.append(f"{self.names[i]} {way} to {ticks(abs(e['end'] - t))} from {self.names[e['target']]} for {e['cost']} SP{over}. {e['pilot_sp'] + e['move_sp']} left.")
        self.add(2, "move", rows[0]["ship"] if len(rows) == 1 else None, f"Bid {rows[0]['turn']}: " + ", ".join(self.names[e["ship"]] for e in rows) + (" moves" if len(rows) == 1 else " move"), lines=lines)

    def on_allocate(self, e):
        i = e["ship"]
        lines = [f"{e['sp']} pilot success points were left. Limits are {self.S[i, E.OFF]} Offense and {self.S[i, E.DEF]} Defense; points past a limit cost 2, up to double the limit.",
                 f"Orders: {POSTURE[e['posture']]} first. Nearest enemy is {ticks(e['nearest'])} away."]
        if e["lost"]: lines.append("A Beginner pilot cannot fly tactically during a Hard Burn.")
        if e["far"]: lines.append(f"{e['far']} of 3 rounds at 10 ticks or more.")
        self.add(2, "allocate", i, f"{self.names[i]} flies with Offense {e['offense']}, Defense {e['defense']}", lines=lines)

    def on_dogfight(self, e):
        a, b = self.names[e["ship"]], self.names[e["target"]]
        one, two = e["dice"] - e["offense"] + e["target_defense"], e["dice"] - e["target_offense"] + e["defense"]
        self.add(2, "dogfight", None, f"{a} and {b} are in the same tick: {e['range'] * 100} km apart",
                 lines=[f"The 1d6-1 roll is {e['dice']}.", f"{a} closing: {e['dice']} - Offense {e['offense']} + {b}'s Defense {e['target_defense']} = {one}.",
                        f"{b} closing: {e['dice']} - Offense {e['target_offense']} + {a}'s Defense {e['defense']} = {two}.",
                        "The shorter one counts, from 0 to 9, times 100 km."])

    def on_board(self, e):
        i, t = e["ship"], e["target"]; a, b = self.names[i], self.names[t]
        one = roll(a, e["dice"], [("Disruption / 4", -(e["dis"] // 4))], 0); two = roll(b, e["target_dice"], [("Disruption / 4", -(e["target_dis"] // 4))], 0)
        for r in (one, two): r["need"] = None
        need = int(self.G[E.G_BOARD])
        if e["result"] == 1: self.ships[t]["state"] = 1; head = f"{a} captures {b}"
        elif e["result"] == -1: self.ships[i]["dis"] += 8; self.ships[i]["state"] = e["state"]; head = f"{b} throws back {a}'s boarding party"
        else: head = f"{a} boards {b}, and the fight goes on"
        self.add(2, "board", i, head, [one, two], [f"The difference is {e['margin']:+d}. {need:+d} captures the ship, and {-need} loses the party and adds 8 disruption."],
                 "end" if e["result"] == 1 else "bad" if e["result"] else "")

    def on_overrun(self, e):
        a, b = self.names[e["ship"]], self.names[e["target"]]
        self.add(2, "overrun", None, f"{a} flies past {b}: {e['range'] * 100} km apart", lines=[f"The 1d6-1 roll is {e['dice']}, times 100 km.", "Both ships may fire before it leaves. A gun that fires now cannot fire again this round."])

    # ---- fire ----------------------------------------------------------------
    def on_decoyed(self, e):
        i = e["ship"]
        if e["gone"]: self.ships[i]["decoy"] = 0
        self.add(3, "decoyed", i, f"That shot was aimed at {self.names[i]}'s decoy" + (" and destroys it" if e["gone"] else ""),
                 lines=[f"{self.gun(e['gun'])} could not tell them apart. Such a shot goes at the decoy {self.G[E.G_DECOY]}% of the time."], tone="good")

    def on_softkill(self, e):
        i = e["ship"]; soft = int(self.G[E.G_SOFT])
        r = roll("ECM on a missile (Sensor operations)", e["dice"], [("Skill", e["bonus"]), ("Missile", soft), ("Disruption", -e["dis"]), ("Enemy jammer", -e["jam"])]
                 + eased(soft - e["dis"] - e["jam"], e["eased"], int(self.S[i, E.SENS_LV])), 10 + e["need"])
        if r["by"] != e["margin"] - e["need"]: self.problems.append(f"Round {self.round}: ECM on a missile gives {r['by']}, the engine has {e['margin'] - e['need']}")
        if r["ok"]: self.missiles.pop(e["slot"], None)
        self.add(3, "softkill", i, f"{self.names[i]}'s ECM {'blinds a missile' if r['ok'] else 'fails to blind a missile'}", [r],
                 [f"The roll must be made by {e['need']}, the missile's targeting score. Each try costs 5 REA."], "good" if r["ok"] else "bad")

    def on_flare(self, e):
        i = e["ship"]
        r = roll("Flare (Sensor operations)", e["dice"], [("Skill", e["bonus"]), ("Flare", int(self.G[E.G_FLARE])), ("Disruption", -e["dis"]), ("Enemy jammer", -e["jam"])] + eased(-e["dis"] - e["jam"], e["eased"], int(self.S[i, E.SENS_LV])), 10 + e["need"])
        if r["by"] != e["margin"] - e["need"]: self.problems.append(f"Round {self.round}: a flare gives {r['by']}, the engine has {e['margin'] - e['need']}")
        if r["ok"]: self.missiles.pop(e["slot"], None)
        self.add(3, "flare", i, f"{self.names[i]}'s flare {'draws a missile away' if r['ok'] else 'fails to fool a missile'}", [r],
                 [f"The roll must be made by {e['need']}, the missile's targeting score. {e['left']} flare{'' if e['left'] == 1 else 's'} left."], "good" if r["ok"] else "bad")

    def on_hold(self, e):
        i = e["ship"]; w = e["gun"]
        why = {E.H_RECHARGE: f"recharging until round {e['value']}", E.H_RANGE: f"out of range at {ticks(e['value'])}, and it reaches {e['need']}",
               E.H_AMMO: "out of ammunition", E.H_TARGET: "it has no target", E.H_REA: "no REA left to fire", E.H_PASSED: "it already fired as the ships passed",
               E.H_LOCK: f"no lock on the stealth hull, which takes a sensor roll made by {e['need']}",
               E.H_SAVE: f"the captain is saving it at {ticks(e['value'])}",
               E.H_POOR: f"the best shot is {e['value']:+d}, and {e['need']:+d} is the least worth taking"}[e["reason"]]
        self.add(3, "hold", i, f"{self.names[i]}, {self.gun(w)} holds fire: {why}", tone="quiet")

    def on_shot(self, e):
        i, t, w = e["ship"], e["target"], e["gun"]; lv = int(self.W[w, E.W_GUN_LV])
        raw = e["range_mod"] + e["suite"] - e["dis"]
        r = roll("To hit", e["dice"], [("Skill", e["skill"]), (f"Range {dist(e['km'])}", e["range_mod"]), ("Sensor Suite", e["suite"]), ("Disruption", -e["dis"])]
                 + eased(raw, e["eased"], lv) + [("Weapon", e["bonus"]), ("Offense", e["offense"]), (f"{self.names[t]}'s Defense", -e["defense"]), ("ECM", e["ecm"]), ("Stealth hull", e["hide"]), ("Aim", e["aim"]), ("Captain", e["lent"])])
        if r["by"] != e["margin"]: self.problems.append(f"Round {self.round}: a shot's modifiers give {r['by']}, the engine has {e['margin']}")
        self.add(3, "shot", i, f"{self.names[i]}, {self.gun(w)} fires at {self.names[t]} and {'hits by ' + str(r['by']) if r['ok'] else 'misses by ' + str(-r['by'])}",
                 [r], [f"Range penalty is -1 per {self.W[w, E.W_KM]:,} km."], "good" if r["ok"] else "bad")

    def on_dodge(self, e):
        i = e["ship"]; miss = e["needed"] < 0
        r = roll("Pilot", e["dice"], [("Skill", e["bonus"]), ("Disruption", -e["dis"])] + eased(-e["dis"], e["eased"], int(self.S[i, E.PILOT_LV])), 10 + max(0, e["needed"]))
        head = f"{self.names[i]} dodges, but the shot had missed anyway" if miss else f"{self.names[i]} {'dodges the shot' if e['worked'] else 'fails to dodge'}"
        line = "The dodge is called before the shot is rolled, so it is spent." if miss else f"The shot hit by {e['needed']}, so the dodge must be made by {e['needed']} or more."
        self.add(3, "dodge", i, head, [r], [line, f"{e['left']} dodge{'' if e['left'] == 1 else 's'} left this round."], "quiet" if miss else "good" if e["worked"] else "bad")

    def on_damage(self, e):
        rs = []; lines = []; base = e["base"]
        if e["charge"]: base = base * (10 + e["charge"]) // 10; lines.append(f"Capacitor charge raises {e['base']} damage to {base}.")
        if e["save_dice"] >= 0:
            s = roll("Armor save", e["save_dice"], [(f"PEN Defense {e['pen_def']} against {base}", e["save_mod"])]); rs.append(s)
            lines.append("The armor holds, so damage is read on the Impact chart." if s["ok"] else "The shot penetrates." + (" It hit by 6 or more, so the margin doubles." if e["used"] != e["margin"] else ""))
        table = E.PENT if e["chart"] else E.IMP; k = max(0, min(len(table) - 1, e["dice"] + e["used"]))
        d = roll("Damage", e["dice"], [("Hit margin" + (" doubled" if e["used"] != e["margin"] else "") if e["gun"] >= 0 else "Direct hit" if e["used"] else "Blast", e["used"])]); d["need"] = None; rs.append(d)
        lines.append(f"{k} on the {'Penetrating' if e['chart'] else 'Impact'} chart is x{table[k]:.4g}: {base:,} x {table[k]:.4g} = {e['total']:,}.")
        self.add(3 if e["gun"] >= 0 else 2, "damage", e["ship"], f"{self.names[e['ship']]}, {self.gun(e['gun'])} does {e['total']:,} damage before defenses", rs, lines)
        self.source = e["gun"]

    def on_hit(self, e):
        i = e["ship"]; n = self.names[i]; ship = self.ships[i]; dp = int(self.S[i, E.DP]); lines = []; rs = []
        for k, what in (("field_took", "Power field absorbs"), ("armor_took", "Armor stops"), ("bp_took", "Buffer Points absorb")):
            if e[k]: lines.append(f"{what} {e[k]:,}.")
        ship.update(bp=e["bp"], field=e["field"], lost=ship["lost"] + e["dp_took"], dis=ship["dis"] + e["disruption"], state=e["state"])
        if ship["lost"] != e["dp_lost"]: self.problems.append(f"Round {self.round}: {n} should have lost {ship['lost']}, the engine has {e['dp_lost']}")
        if not e["dp_took"]:
            self.add(3 if self.source >= 0 else 2, "hit", i, f"{n}'s defenses stop it all", lines=lines, tone="quiet"); return
        lines.append(f"{e['dp_took']:,} DP lost. That makes {e['dp_lost']:,} of {dp:,}.")
        lines.append(f"The hit did {SIZE[e['size']]}, and the ship was {CONDITION[e['condition']].replace('Structural Damage', 'structural damage') if e['condition'] == 0 else 'at ' + CONDITION[e['condition']]}.")
        if e["row"]:
            r = roll("Structure", e["dice"], [("Ship", int(self.G[E.G_STRUCT]))]); rs.append(r)
            lines.append(f"{e['margin']:+d} on the {ROW[e['row']]} row: {EFFECT[e['disruption']]}" + (f", {e['disruption']} disruption." if e["disruption"] else "."))
        else: lines.append("Too small to need a Structure Roll.")
        head = f"{n} loses {e['dp_took']:,} DP" + (f" and takes {e['disruption']} disruption" if e["disruption"] else "")
        if e["state"] == 1: head += ". It is out of the fight"
        self.add(3 if self.source >= 0 else 2, "hit", i, head, rs, lines, "end" if e["state"] == 1 else "bad")

    def on_launch(self, e):
        self.missiles[e["slot"]] = dict(target=e["target"], by=e["ship"], d=e["distance"], dmg=e["damage"])
        self.add(3, "launch", e["ship"], f"{self.names[e['ship']]}, {self.gun(e['gun'])} launches at {self.names[e['target']]}",
                 lines=[f"{ticks(e['distance'])} to go, {e['damage']:,} base damage. {e['left']} left aboard."])

    def on_intercept(self, e):
        raw = e["range_mod"] - e["dis"]
        r = roll("To hit the missile", e["dice"], [("Skill", e["skill"]), (f"Range {dist(e['km'])}", e["range_mod"]), ("Disruption", -e["dis"])]
                 + eased(raw, e["eased"], int(self.W[e["gun"], E.W_GUN_LV])) + [("Offense", e["offense"]), ("Missile is hard to hit", e["penalty"])])
        if r["by"] != e["margin"]: self.problems.append(f"Round {self.round}: a shot at a missile gives {r['by']}, the engine has {e['margin']}")
        if r["ok"]: self.missiles.pop(e["slot"], None)
        self.add(3, "intercept", e["ship"], f"{self.names[e['ship']]}, {self.gun(e['gun'])} {'shoots down a missile' if r['ok'] else 'misses an incoming missile'}", [r], tone="good" if r["ok"] else "bad")


def as_text(told, title=""):
    """The whole fight as plain text, for reading or printing."""
    out = [title] if title else []; where = None
    for s in told["steps"]:
        if s["r"] != (where or (0,))[0]: out.append(f"\n{'=' * 20} ROUND {s['r']} {'=' * 20}")
        if (s["r"], s["p"]) != where: where = (s["r"], s["p"]); out.append(f"\n-- {PHASES[s['p']]} --")
        out.append(s["h"])
        for r in s["rolls"]:
            sums = f"rolled {r['dice']}" + "".join(f", {k} {v:+d}" for k, v in r["mods"]) + f" = {r['total']}"
            if r["need"] is not None: sums += f" against {r['need']}: {'made' if r['ok'] else 'failed'} by {abs(r['by'])}"
            out.append(f"    [{r['name']}] {sums}")
        out += ["    " + x for x in s["lines"]]
    return "\n".join(out) + "\n"
