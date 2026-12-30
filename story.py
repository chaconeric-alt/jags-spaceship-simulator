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
SYSTEM = ("the ship itself", "engine", "crew", "hull", "life support", "weapons", "sensors and computers", "cargo")
POST = ("pilot", "engineer", "sensor operator", "captain", "assistant engineer")
SIZE = ("less than a third of its DP", "a third of its DP or more", "its full DP or more", "twice its DP or more")
CONDITION = ("undamaged or nearly so", "Light Structural Damage", "Major Structural Damage", "Critical Structural Damage")
ROW = ("none", "Light", "Major", "Critical")
EFFECT = {0: "no effect", 4: "Shaken", 8: "Service Interruption", 16: "System Failure (minor)", 20: "System Failure (major)",
          28: "System Failure (critical)", 56: "System Failure (catastrophic)"}

RESULT = ("No effect", "Standard", "Major", "Critical", "Catastrophic")
STEP = ("clear", "weakened", "half strength", "barely working", "shut down")
WEAK = ("works again", "at three quarters strength", "at half strength", "at a quarter strength", "shut down")
GRIP = ("free", "slowed", "every tick costs 2", "stopped", "engines shut down")
GRIPPED = ("", "It loses 2 movement success points each round.", "It also pays 2 for every tick, and cannot open the range or disengage.",
           "It cannot move at all, and its maneuver limits are halved.", "Its engines are shut down: no movement, no Offense and no Defense.")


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
        self.electronic = bool(S[:, [E.SUITE, E.ECM, E.JAMMER, E.STEALTH, E.DECOYS, E.CAPT_LV, E.DARK, E.RADAR]].any() or (len(W) and (W[:, E.W_EFFECT] <= E.R_SYSTEMS).any() and W[:, E.W_EFFECT].any()))

    def gun(self, w):
        return "Missile" if w < 0 else f"Gunner {self.number[w]} ({self.gun_name[w]})"

    def sick(self, i, dis):
        """The modifiers for disruption and a systems virus, which the log gives as one number."""
        v = self.ships[i]["virus"]
        return [("Disruption", -(dis - v)), ("Systems virus", -v)]

    def tell(self, seed, plans):
        """Runs one fight and returns its result, rounds and steps."""
        size = 20000
        while True:
            log = E.new_log(size); out = np.zeros((len(self.S), len(E.OUT)), np.int64)
            res, rounds, n, how = E.fight(seed, self.S, self.W, plans, self.G, out, log)
            if n < size: break
            size *= 4
        self.source = self.phase = 0; self.steps = []; self.problems = []; self.missiles = {}; self.jinx = {}; self.weak = {}
        self.struck = [set() for _ in self.names]      # the crew and cargo hits each ship has taken
        self.ships = [dict(pos=0, lost=0, bp=0, field=0, dis=0, state=0, decoy=0, virus=0, grip=0, blind=0, fire=0, engine=0, hull=0, lasting=0, dock=0, fuel=0) for _ in self.names]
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
                 3: "The ships part by agreement" if how == E.BY_AGREEMENT else "Both fleets give up" if self.steps and self.steps[-1]["k"] == "gaveup" else "One side broke off and got away", 4: "Both sides are knocked out"}[res]
        self.add(4, "result", None, f"{words} after {rounds} round{'' if rounds == 1 else 's'}")
        return dict(result=int(res), rounds=int(rounds), steps=self.steps, problems=self.problems)

    def add(self, phase, kind, ship, head, rolls=(), lines=(), tone=""):
        self.steps.append(dict(r=self.round, p=phase, k=kind, s=ship, h=head, rolls=list(rolls), lines=list(lines), tone=tone,
                               ships=[dict(s) for s in self.ships], missiles=[dict(m) for m in self.missiles.values()]))

    def sensing(self, i, bonus):
        """The sensor operator's skill, with what old computers take off it shown on its own."""
        old = int(self.S[i, E.OLD]); return [("Skill", bonus + old), ("Old computers", -old)]

    # ---- pre-round -----------------------------------------------------------
    def on_state(self, rows):
        now = [dict(pos=e["pos"], lost=e["dp_lost"], bp=e["bp"], field=e["field"], dis=e["dis"], state=e["state"], decoy=e["decoy"], virus=e["virus"], grip=e["grip"], blind=e["blind"], **{k: e[k] for k in ("fire", "engine", "hull", "lasting", "dock", "fuel")}) for e in rows]
        if self.steps and now != self.ships:   # the steps so far should add up to what the engine holds
            self.problems.append(f"Round {self.round}: the steps give {self.ships}, the engine has {now}")
        done = self.steps and self.steps[-1]["r"] == self.round
        guns = [(e["jinxed"], e["weak"]) for e in rows]; told = [tuple(sum(v for w, v in q.items() if self.W[w, E.W_SHIP] == i) for q in (self.jinx, self.weak)) for i in range(len(rows))]
        if self.steps and guns != told: self.problems.append(f"Round {self.round}: the steps give guns {told}, the engine has {guns}")
        self.ships = now
        if done: return                        # the closing snapshot, only used for the check above
        lines = []
        for i, e in enumerate(rows):
            if e["state"]: continue
            foes = [abs(e["pos"] - q["pos"]) for j, q in enumerate(rows) if q["state"] == 0 and self.S[j, E.SIDE] != self.S[i, E.SIDE]]
            t = f"{self.names[i]}: nearest enemy {ticks(min(foes))} away" if foes else f"{self.names[i]}: no enemy left"
            if e["dp_lost"]: t += f", {e['dp_lost']:,} of {self.S[i, E.DP]:,} DP lost"
            if e["dis"]: t += f", disruption {e['dis']}"
            if e["far"]: t += f", {e['far']} of 3 rounds at {self.G[E.G_CLEAR]} ticks or more"
            if e["running"]: t += ", running"
            t += f", {e['fuel']} fuel left"
            if e["decoy"]: t += ", a decoy beside it"
            if e["virus"]: t += f", a systems virus at -{e['virus']}"
            if e["grip"]: t += f", held ({GRIP[e['grip']]})"
            if e["blind"]: t += f", sensors hurt ({STEP[e['blind']]})"
            if e["fire"]: t += f", on fire ({e['fire']:,} damage a round before the dice)"
            if e["engine"]: t += ", engine out"
            if e["hull"]: t += ", hull damaged"
            if e["lasting"]: t += f", {e['lasting']} disruption cannot be repaired"
            if e["dock"]: t += ", locked to another ship"
            if e["jinxed"]: t += f", a targeting virus on {e['jinxed']} gun{'' if e['jinxed'] == 1 else 's'}"
            for w, v in self.weak.items():
                if v and self.W[w, E.W_SHIP] == i: t += f", {self.gun(w)} {WEAK[v]}"
            lines.append(t)
        G = self.G; r = self.round
        if r <= G[E.G_COLD]: lines.append(f"Side B is surprised: its guns and power fields are down {'this round' if r == G[E.G_COLD] else 'for ' + str(G[E.G_COLD] - r + 1) + ' rounds'}." + (" It cannot maneuver, boost or dodge." if r <= G[E.G_STUN] else " It can neither boost nor dodge." if r <= G[E.G_GREEN] else ""))
        self.add(0, "round", None, f"Round {self.round} begins", lines=lines)

    def on_escape(self, e):
        self.ships[e["ship"]]["state"] = 2
        self.add(0, "escape", e["ship"], f"{self.names[e['ship']]} " + ("has gone unseen for 2 rounds and slips away" if e["unseen"] else f"has stayed {self.G[E.G_CLEAR]} ticks clear for 3 rounds and escapes"), tone="end")

    def on_converge(self, e):
        lines = []
        if e["low"] >= 0:
            for ship in self.ships:
                if ship["state"] == 0: ship["pos"] = min(e["high"], max(e["low"], ship["pos"]))
        if e["low"] >= 0: lines.append(f"The Position Line is down to {e['high'] - e['low'] + 1} spaces, and no ship can move past its ends." + (f" {e['moved']} ship{' was' if e['moved'] == 1 else 's were'} on a lost space and moved in with it." if e["moved"] else ""))
        if e["bonus"]: lines.append(f"Every shot at a ship gets {e['bonus']:+d} to hit.")
        self.add(0, "converge", None, "The ships' courses converge", lines=lines, tone="quiet")

    def on_leave(self, e):
        for s in self.ships:
            if s["state"] == 0: s["state"] = 2
        self.add(0, "part", None, "Nobody left wants to fight, so the ships part by agreement", tone="end")

    def on_fuel(self, e):
        n = self.names[e["ship"]]; self.ships[e["ship"]].update(fuel=e["left"], state=e["out"]); lines = ["Every 10 rounds of combat cost one."]
        if e["out"]: self.add(0, "fuel", e["ship"], f"{n} has run out of fuel and drifts. It is out of the fight", lines=lines, tone="end"); return
        self.add(0, "fuel", e["ship"], f"{n} has used another burn of fuel, {e['left']} left", lines=lines + self.dry(e["left"]), tone="quiet")

    @staticmethod
    def dry(left): return [] if left else ["Nothing is left to slow down with at the end of the trip."]

    def on_situation(self, e):
        s = e["situation"]; lines = [MOOD[s % 3] + "."]
        if s // 3 % 2: lines.append("Its slow weapons are recharging.")
        if s >= 6: lines.append("The enemy's slow weapons are recharging.")
        self.add(0, "situation", e["ship"], f"{self.names[e['ship']]} targets {self.names[e['target']]}, {ticks(e['distance'])} away", lines=lines)

    # ---- trial rules (see trial.py) ------------------------------------------
    def on_raised(self, e):
        i = e["ship"]; self.ships[i]["field"] = e["field"]
        self.add(0, "raised", i, f"{self.names[i]}'s power field comes back up at {e['field']:,}")

    def on_shed(self, e):
        self.add(0, "shed", e["ship"], f"{self.names[e['ship']]}'s polymer shell breaks away", lines=["Its Buffer Points are gone, and so is its -1 to Move, Offense and Defense."])

    def on_dark(self, e):
        i = e["ship"]; self.ships[i]["field"] = 0
        self.add(1, "dark", i, f"{self.names[i]} goes dark", lines=[f"Its power field is down. An enemy sees it only with a sensor roll made by {e['margin']} or more."], tone="good")

    def on_shown(self, e):
        i = e["ship"]; why = {E.BY_FIRING: "Firing gives it away.", E.BY_CONTACT: "An enemy is in the same tick.", E.BY_CHARGE: "A depth charge goes off close by and lights it up."}[e["why"]]
        self.add(3 if e["why"] == E.BY_FIRING else 2, "shown", i, f"{self.names[i]} is in plain view", lines=[why + " It cannot hide again before the round after next."], tone="bad")

    def on_lostlock(self, e):
        self.missiles.pop(e["slot"], None)
        self.add(0, "lostlock", e["ship"], f"A missile loses {self.names[e['ship']]}", lines=["The ship has gone dark, and the ship that launched the missile cannot see it either."], tone="good")

    def on_link(self, e):
        self.add(2, "link", e["ship"], f"{self.names[e['ship']]} shares its {('', 'Sensor Suite', 'ECM', 'Sensor Suite and ECM')[e['what']]} with {self.names[e['friend']]}", lines=["The data link reaches friends in the same tick. The ship that shares goes without."])

    def on_charge(self, e):
        n = e["round"] - self.round
        self.add(3, "charge", e["ship"], f"{self.names[e['ship']]} drops a depth charge where {self.names[e['target']]} was last seen", lines=[f"It is {ticks(e['distance'])} away and goes off in {n} round{'' if n == 1 else 's'}, lighting up every hidden ship within a tick."])

    def on_bloom(self, e):
        self.add(3, "bloom", e["ship"], f"{self.names[e['ship']]}, {self.gun(e['gun'])} fires a plasma bloom at {self.names[e['target']]}", lines=[f"It fills the tick {ticks(e['distance'])} away. It needs no roll to hit, and every ship there takes it."])

    def on_swept(self, e):
        self.missiles.pop(e["slot"], None)
        self.add(3, "swept", None, "The bloom destroys a missile", lines=[f"Each missile in the tick is destroyed on 1 or 2 on 1d6, and this one rolled {e['die']}."], tone="good")

    def on_evade(self, e):
        i = e["ship"]; miss = e["after"] < 0
        self.add(3, "evade", i, f"{self.names[i]}'s pilot spends {e['margin'] - e['after']} from the Evasion pool", lines=[f"The shot hit by {e['margin']}. " + ("Now it misses." if miss else f"Now it hits by {e['after']}, so its margin does not double.") + f" {e['left']} left."], tone="good")

    def on_ignite(self, e):
        i = e["ship"]; self.ships[i]["fire"] = e["fire"]
        self.add(self.phase, "ignite", i, f"Strange matter burns aboard {self.names[i]}", lines=[f"It does {e['fire']:,} base damage every round until the engineer puts it out."], tone="bad")

    def on_seized(self, e):
        self.add(3, "seized", e["ship"], f"{self.names[e['ship']]}, {self.gun(e['gun'])} shuts down " + ("until the end of next round" if e["rounds"] == 1 else f"for the next {e['rounds']} rounds"), lines=[f"The dice came up {e['dice']} before any modifiers, and this gun seizes under {e['need']}."], tone="bad")

    def on_exposed(self, e):
        self.phase = 0; self.add(0, "exposed", e["ship"], f"{self.names[e['ship']]}'s bare reactor floods the crew with radiation", lines=[f"Everyone rolls against CON 12, at -{e['intensity'] // 10} for Intensity {e['intensity']}. It happens once a fight, and only those who fail are listed."], tone="bad")

    def on_tinder(self, e):
        i = e["ship"]; self.ships[i]["fire"] += e["fire"]
        self.add(self.phase, "tinder", i, f"A fire breaks out aboard {self.names[i]}" if e["fire"] else f"No fire breaks out aboard {self.names[i]}",
                 lines=[f"The ship is a fire hazard, so 1 or 2 on 1d6 starts one after 8 or more disruption. The roll is {e['dice']}."] + ([f"It does {e['fire']:,} base damage every round until the engineer puts it out."] if e["fire"] else []), tone="bad" if e["fire"] else "good")

    def on_explode(self, e):
        i, t = e["ship"], e["target"]; n = self.names[i]; self.phase = e["phase"]
        if t < 0: self.add(self.phase, "explode", i, f"{n}'s unstable reactor explodes, with nobody else in the tick", tone="bad"); return
        d = roll("Damage", e["dice"], [("Blast", 0)]); d["need"] = None
        self.add(self.phase, "explode", i, f"{n}'s unstable reactor explodes and does {e['total']:,} damage to {self.names[t]} before defenses", [d], [f"{e['base']:,} base Impact damage, equal to its DP, to every ship in the tick."], "bad")

    # ---- initiative ----------------------------------------------------------
    def on_captain(self, e):
        r = roll("Tactics", e["dice"], [("Skill", e["bonus"])]); who = CAPTAIN[e["helps"]]
        self.add(1, "captain", e["ship"], f"{self.names[e['ship']]}'s captain " + (f"adds {e['lent']} to the {who}" if e["lent"] else "is no help this round"), [r],
                 ["A captain who makes the Tactics roll adds their skill level to one crew roll. Disruption does not affect it."], "good" if e["lent"] else "bad")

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
        r = [roll("Engineering", e["dice"], [("Skill", e["bonus"])] + (self.sick(i, -hurt) if hurt else []) + eased(hurt, e["eased"], level) + [("Captain", e["lent"])])]; ok = e["margin"] >= 0; lines = []
        if r[0]["by"] != e["margin"]: self.problems.append(f"Round {self.round}: the engineering roll gives {r[0]['by']}, the engine has {e['margin']}")
        if e["repairing"]:
            ship["dis"] = e["dis"]
            head = f"{n}'s engineer repairs {e['fixed']} disruption, {e['dis']} left" if e["fixed"] else f"{n}'s engineer fails to repair any disruption"
            lines.append(("Its worn-out parts take two success points to repair 1 disruption." if self.S[i, E.WORN] else "Each success point repairs 1 disruption.") + " Disruption does not affect this roll.")
        elif e["order"] == E.E_NONE:
            head = f"{n}'s engineer stands by"; r = []
        elif not ok:
            head = f"{n}'s engineer fails to {self.verb(e['order'])}"
        elif e["order"] == E.E_BOOST:
            head = f"{n}'s engineer boosts the engines: +{e['gained']} movement"; lines.append(f"A boost adds the engineer's level ({level})" + (f", and the flywheel's level adds {e['gained'] - level}." if e["gained"] > level else "."))
        elif e["order"] == E.E_BURN:
            head = f"{n} is in a Hard Burn: +8 movement"; free = int(self.G[E.G_BURN_LIMIT] + self.S[i, E.EXTRA_FUEL])
            lines.append(f"Hard Burn {e['burns']} of this fight, {e['fuel']} fuel left." + (f" Only a desperate captain makes more than {free}." if e["burns"] > free else "")); lines += self.dry(e["fuel"])
        elif e["order"] == E.E_FLY and self.S[i, E.FLYWHEEL]:
            head = f"{n}'s flywheel holds {e['fly']} points: level {E.flywheel_level(e['fly'])}"
            lines.append("It reaches level 1 at 10 points, 2 at 25, 3 at 46 and 4 at 66. Each level adds 2 to every later boost, but the engineer cannot boost while charging it.")
        elif e["order"] == E.E_SHIELD and self.S[i, E.RECHARGE]:
            head = f"{n}'s engineer raises the power field to {e['field']:,}"
        elif e["order"] == E.E_WEAPON and self.S[i, E.CAPACITOR]:
            head = f"{n}'s engineer charges the Capacitor Grid: {e['charge']} of 20 points"
            lines.append("Each point adds 10% to one shot from an energy weapon, up to 10 points a shot.")
        else:
            head = f"{n} has no equipment for \"{order}\", so nothing happens"
        ship["field"] = e["field"]; ship["fuel"] = e["fuel"]
        if e["burn"] > 1 and e["order"] == E.E_BURN: lines.append(f"The burn lasts {ticks(e['burn']).replace('tick', 'round')} including this one.")
        self.add(1, "engineer", i, head, r, lines, "good" if ok and r else "bad" if r else "")

    @staticmethod
    def verb(order):
        return {E.E_BOOST: "boost the engines", E.E_BURN: "start a Hard Burn", E.E_FLY: "charge the flywheel", E.E_SHIELD: "recharge the power field",
                E.E_WEAPON: "charge the weapons"}.get(order, "help")

    def on_pilot(self, e):
        i = e["ship"]; lv = int(self.S[i, E.PILOT_LV]); total = e["pilot_sp"] + e["move_sp"]
        r = roll("Pilot", e["dice"], [("Skill", e["bonus"])] + self.sick(i, e["dis"]) + [("Loose governor", -e["loose"])] + eased(-e["dis"] - e["loose"], e["eased"], lv) + [("Captain", e["lent"])])
        self.check(r, e["margin"], "a pilot roll"); lines = [f"The engines add {e['move_sp']}{' (Hard Burn +8 included)' if e['burning'] else ''}, which makes {total} to spend on moving or on Offense and Defense."] if e["move_sp"] else []
        lines += [f"REA left for {e['dodges']} dodge{'' if e['dodges'] == 1 else 's'} this round."]
        self.add(1, "pilot", i, f"{self.names[i]}'s pilot makes {e['pilot_sp']} success point{'' if e['pilot_sp'] == 1 else 's'}", [r], lines, "good" if r["ok"] else "bad")

    def on_sensors(self, e):
        if not self.electronic: return          # the roll changes nothing unless a ship has electronics
        i = e["ship"]
        S = self.S; jobs = e["jobs"]; emp = -2 * self.ships[i]["blind"]; penalty = -e["dis"] - e["jam"] + emp; lines = []
        r = roll("Sensor operations", e["dice"], self.sensing(i, e["bonus"]) + self.sick(i, e["dis"]) + [("EMP", emp), ("Enemy jammer", -e["jam"])] + eased(penalty, e["eased"], int(S[i, E.SENS_LV])) + [("Captain", e["lent"])])
        if r["by"] != e["margin"]: self.problems.append(f"Round {self.round}: the sensor roll gives {r['by']}, the engine has {e['margin']}")
        idle = [n for (j, n), c in zip(JOBS, (E.SUITE, E.ECM, E.JAMMER)) if S[i, c] and not jobs & j]
        if jobs & E.J_SUITE: lines.append(f"Sensor Suite {'cuts range penalties by ' + str(self.S[i, E.SENS_LV]) if r['ok'] else 'gives nothing'} this round.")
        if jobs & E.J_ECM: lines.append(f"ECM {'gives -' + str(self.S[i, E.ECM]) + ' to any enemy whose sensor roll is lower' if r['ok'] else 'does nothing'} this round.")
        if jobs & E.J_JAM: lines.append(f"The jammer {'takes ' + str(S[i, E.JAMMER] * self.G[E.G_JAM]) + ' from every enemy sensor roll this round' if e['dice'] + e['bonus'] + eased_by(-e['dis'] + emp, int(S[i, E.SENS_LV])) + e['lent'] >= 10 else 'does nothing this round'}.")
        if jobs & E.J_DECOY:
            if r["ok"]: self.ships[i]["decoy"] = 1
            lines.append((f"A decoy flies beside the ship. An enemy whose sensor roll is made by less than {e['margin']} may hit it instead." if r["ok"] else "A decoy is launched, but it fools nobody.") + f" {e['decoys']} left.")
        if any(S[j, E.STEALTH] and S[j, E.SIDE] != S[i, E.SIDE] and self.ships[j]["state"] == 0 for j in range(len(S))):
            need = int(self.G[E.G_LOCK]); lines.append(f"The roll must be made by {need} to lock on to a stealth hull, and it {'does' if e['margin'] >= need else 'does not'}.")
        if jobs & E.J_RADAR: lines.append(f"The defense radar {'gives +' + str(S[i, E.SENS_LV]) + ' to shots at missiles and fighters, for every friend in the same tick' if r['ok'] else 'gives nothing'} this round.")
        if jobs & E.J_DARK and not r["ok"]: lines.append("The ship fails to go dark.")
        if jobs: lines.append(f"The Sensor Suite and ECM cost {self.G[E.G_SUITE]} REA each, " + ("Deep Stealth costs 8, " if jobs & E.J_DARK else "") + "and any other job costs 5." + (f" No REA is spent on the {' or the '.join(idle)}." if idle else ""))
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
        phase = 2 if rows[0]["result"] in (E.M_CLOSER, E.M_ARRIVED) or rows[0]["result"] == E.M_SPENT and rows[0]["distance"] else 0      # they go off before anyone rolls
        for e in rows:
            t = self.names[e["target"]]; a = f"{self.names[e['shooter']]}'s missile"; m = self.missiles.get(e["slot"])
            if e["result"] == E.M_CLOSER: lines.append(f"{a} closes on {t}: {ticks(e['distance'])} to go, fuel for {e['fuel']} more rounds.")
            elif e["result"] == E.M_ARRIVED: lines.append(f"{a} reaches {t}. It goes off next round unless shot down or evaded.")
            elif e["result"] == E.M_EVADED: lines.append(f"{t} evades {a} (its Defense {e['defense']} against {e['offense']}). It comes around again.")
            elif e["result"] == E.M_SPENT: lines.append(f"{a} runs out of fuel.")
            elif e["result"] == E.M_BLAST: lines.append("It never got a direct hit, but it was close enough for the blast to reach."); near = True
            elif e["result"] == E.M_FOOLED: lines.append(f"{a} goes for {t}'s decoy and destroys it: 1 to {self.G[E.G_DECOY]} on 1d6."); self.ships[e["target"]]["decoy"] = 0
            else: lines.append(f"The missile's Offense is {e['offense']} against Defense {e['defense']}, so it gets to 0 km."); bad = True
            if e["result"] in (E.M_SPENT, E.M_BLAST, E.M_HIT, E.M_FOOLED): self.missiles.pop(e["slot"], None)
            elif m: m["d"] = e["distance"]
        head = f"{self.names[rows[0]['shooter']]}'s missile hits {self.names[rows[0]['target']]}" if bad else f"{self.names[rows[0]['shooter']]}'s missile runs out of fuel and explodes near {self.names[rows[0]['target']]}" if near else "Missiles in flight"
        self.add(phase, "missile", None, head, lines=lines, tone="bad" if bad or near else "")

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
        i = e["ship"]; held = self.ships[i]["grip"]; cut = 2 if held >= 3 else 1
        lines = [f"{e['sp']} success points were left. Limits are {self.S[i, E.OFF] // cut} Offense and {self.S[i, E.DEF] // cut} Defense{', halved because the ship is held' if cut > 1 else ''}; points past a limit cost 2, up to {self.G[E.G_PAST]} past it.",
                 f"Orders: {POSTURE[e['posture']]} first. Nearest enemy is {ticks(e['nearest'])} away."]
        if held == 4: lines.append("Its engines are shut down, so it cannot use them.")
        if e["lost"]: lines.append("A Beginner pilot cannot fly tactically during a Hard Burn.")
        if e["far"]: lines.append(f"{e['far']} of 3 rounds at {self.G[E.G_CLEAR]} ticks or more.")
        self.add(2, "allocate", i, f"{self.names[i]} flies with Offense {e['offense']}, Defense {e['defense']}", lines=lines)

    def on_dogfight(self, e):
        a, b = self.names[e["ship"]], self.names[e["target"]]
        one, two = e["dice"] - e["offense"] + e["target_defense"], e["dice"] - e["target_offense"] + e["defense"]
        self.add(2, "dogfight", None, f"{a} and {b} are in the same tick: {e['range'] * 100} km apart",
                 lines=[f"The 1d6-1 roll is {e['dice']}.", f"{a} closing: {e['dice']} - Offense {e['offense']} + {b}'s Defense {e['target_defense']} = {one}.",
                        f"{b} closing: {e['dice']} - Offense {e['target_offense']} + {a}'s Defense {e['defense']} = {two}.",
                        "The shorter one counts, from 0 to 9, times 100 km."])

    # ---- contact: ramming and boarding ----------------------------------------
    def on_ram(self, e):
        i, t = e["ship"], e["target"]; a, b = self.names[i], self.names[t]
        r = roll("Pilot", e["dice"], [("Skill", e["bonus"]), ("Disruption", -e["dis"]), (f"{b}'s Defense", -e["defense"])] + eased(-e["dis"] - e["defense"], e["eased"], int(self.S[i, E.PILOT_LV])) + [("Offense", e["offense"])])
        self.check(r, e["margin"], "a ram"); rs = [r]; lines = ["A ram costs the pilot 5 REA. Both ships take the same Impact damage, based on a tenth of the ramming ship's DP."]
        if r["ok"]:
            d = roll("Damage", e["dice2"], [("Hit margin", e["margin"])]); d["need"] = None; rs.append(d); lines.append(f"{e['base']:,} base damage becomes {e['total']:,}, before each ship's defenses.")
        self.source = 0; self.phase = 2
        self.add(2, "ram", i, f"{a} rams {b}" if r["ok"] else f"{a} tries to ram {b} and misses by {-r['by']}", rs, lines, "bad" if r["ok"] else "")

    def on_dock(self, e):
        i, t = e["ship"], e["target"]; a, b = self.names[i], self.names[t]
        r = roll("Pilot", e["dice"], [("Skill", e["bonus"])] + self.sick(i, e["dis"]) + [(f"{b}'s Defense rating", -e["rating"]), (f"{b}'s Defense this round", -e["defense"])]
                 + eased(-e["dis"] - e["rating"] - e["defense"], e["eased"], int(self.S[i, E.PILOT_LV])) + [("Offense", e["offense"])])
        self.check(r, e["margin"], "a boarding approach"); rs = [r]; lines = ["The Pilot roll gets the ship alongside. The grapple contest then depends only on equipment."]
        if r["ok"]:
            for n, d, m in ((a, e["grapple"], e["grapple_bonus"]), (b, e["target_grapple"], e["target_bonus"])): q = roll(f"{n}'s grapple", d, [("Equipment", m)]); q["need"] = None; rs.append(q)
        if e["held"]: self.ships[i]["dock"] = self.ships[t]["dock"] = 1
        self.add(2, "dock", i, f"{a} locks on to {b} to board it" if e["held"] else f"{b} shakes off {a}'s grapple" if r["ok"] else f"{a} cannot get alongside {b}", rs,
                 lines + (["Neither ship can maneuver while they are locked together."] if e["held"] else []), "good" if e["held"] else "bad")

    def on_breach(self, e):
        i = e["ship"]; a, b = self.names[i], self.names[e["target"]]
        if e["gun"] >= 0: self.add(3, "breach", i, f"{a}'s {self.gun(e['gun'])} opens a hole in {b}", lines=[f"{e['total']:,} DP got past the armor, and 100 is enough to board through."], tone="good"); return
        d = roll("Damage", e["dice"], []); d["need"] = None
        self.add(2, "breach", i, f"{a}'s Boarding Penetrator {'opens' if e['open'] else 'fails to open'} {b}'s hull", [d], [f"2,050 base damage becomes {e['total']:,}, against {e['armor']} armor. It must get 100 through, and does no harm to the ship's DP."], "good" if e["open"] else "bad")

    def on_boarders(self, e):
        i, t = e["ship"], e["target"]; a, b = self.names[i], self.names[t]
        rs = [roll("Boarders", e["dice"], [("Crew and marines", e["bonus"])]), roll("Defenders", e["target_dice"], [("Crew and marines", e["target_bonus"])])]
        for q in rs: q["need"] = None
        head = f"{a}'s boarders take the bridge of {b}" if e["result"] == 1 else f"{b}'s crew throws back {a}'s boarders" if e["result"] else f"{a}'s boarders fight for {b}'s bridge"
        self.add(2, "boarders", i, head, rs, [f"The difference is {e['margin']:+d}. +3 takes the bridge, and -3 loses the boarding party."] + ([f"The lost boarders were crew, so {a}'s pilot, engineer and sensor operator take -{e['lost']} from now on."] if e["lost"] else []),
                 "good" if e["result"] == 1 else "bad" if e["result"] else "")

    def on_seize(self, e):
        i, t = e["ship"], e["target"]; a, b = self.names[i], self.names[t]
        rs = [roll(n, d, [("Skill, less the ship's security", e["bonus"])], e["need"]) for n, d in (("Security systems", e["dice"]), ("Central computer", e["dice2"])) if d >= 0]
        if e["state"]: self.ships[t]["state"] = 1
        left = " and ".join(n for n, k in (("the security system", "security"), ("the computer", "computer")) if not e[k])
        self.add(2, "seize", i, f"{a} captures {b}" if e["state"] else f"{a}'s boarders still have to beat {left}", rs, ["Each roll is at -2 and must be made by 3. Both must succeed before the ship is theirs."], "end" if e["state"] else "")

    def on_clamp(self, e):
        i, t = e["ship"], e["target"]; a, b = self.names[i], self.names[t]; firm = ("none", "Standard", "Major", "Critical", "Catastrophic")
        rs = [roll(f"{a}'s grapple", e["dice"], [("Equipment", e["bonus"]), ("Hard Burn", e["burn"]), ("Nitro", e["nitro"])]), roll(f"{b}'s grapple", e["target_dice"], [("Equipment", e["target_bonus"])])]
        for q in rs: q["need"] = None
        if e["tighten"]: head = f"{a} tightens its grapple on {b}" if e["level"] > e["before"] else f"{a} fails to tighten its grapple on {b}" + (", which may try to pull loose again" if e["margin"] < 0 else ""); good = e["level"] > e["before"]
        else: good = e["margin"] >= 0; head = f"{a} breaks {b}'s grapple" if not e["level"] else f"{a} loosens {b}'s grapple" if good else f"{a} cannot loosen {b}'s grapple"
        self.add(1, "clamp", i, head + (" on a second try" if e["again"] else ""), rs, [f"The difference is {e['margin']:+d}. The grapple was {firm[e['before']]}" + (f" and is now {firm[e['level']]}." if e["level"] and e["level"] != e["before"] else " and is broken." if not e["level"] else " and stays so."),
                 "It takes the pilot 5 REA. The grapple loosens one step for a success, two for 4 or more, three for 7 or more and four for 10 or more."], "good" if good else "bad")

    def on_undock(self, e):
        for k in (e["ship"], e["target"]): self.ships[k]["dock"] = 0
        self.add(2 if self.steps and self.steps[-1]["r"] == self.round and self.steps[-1]["p"] == 2 else 0, "undock", e["ship"], f"{self.names[e['ship']]} and {self.names[e['target']]} come apart")

    def on_gaveup(self, e):
        self.add(4, "gaveup", None, f"Side {'AB'[e['side']]}'s fleet gives up", lines=[f"Only {e['left']} of its {e['of']} ships can still fight. A fleet gives up at the end of a round with over half its ships out."], tone="end")

    # ---- System Failure, fire and radiation ------------------------------------
    def on_failure(self, e):
        i = e["ship"]; n = self.names[i]; ship = self.ships[i]; k = e["system"]; ship["state"] = e["state"]; lines = [f"1d10 is {e['dice']}, and {e['mod']} for how bad the hit was makes {e['number']}."]
        if k == E.Y_BLOWN: head = f"{n} blows up" if e["detail"] else f"{n}'s engines are wrecked. It is out of the fight"; lines.append("At 0 or less the firing captain chooses what happens." if e["number"] <= 0 else "That is the third time its engine has failed.")
        elif k == E.Y_ENGINE:
            ship["engine"] = 1; head = f"{n}'s engine fails"; lines += ["The ship tumbles: no movement, Offense, Defense or dodges, and energy weapons do not fire.", f"The engineer can restart it with {e['left']} success points." if e["left"] < E.GONE else "This time it cannot be restarted."]
        elif k == E.Y_CREW: head = f"The hit reaches {n}'s crew"; lines.append("Everyone rolls against CON 12. Failing is a Major Wound, and making it by less than 3 a Minor Wound.")
        elif k == E.Y_CARGO: head = f"{n}'s cargo is lost"; lines.append(f"{self.S[i, E.CARGO]:,} tons vent into space.")
        elif k == E.Y_LIFE: head = f"{n}'s life support fails"; lines.append("Batteries last 100 hours, so it makes no difference to the fight.")
        elif k == E.Y_GUNS: head = f"{n} loses " + (self.gun(e["gun"]) + (" and the rest of its battery" if self.battery_mates(e["gun"]) else "") if e["gun"] >= 0 else "no more guns"); lines.append("The firing captain chooses the weapon. The engineer can restart it with 15 success points.")
        elif k == E.Y_SENSORS: head = f"{n}'s sensors and computers fail: -{e['detail']} on every shot"; lines.append("The engineer can restart them with 30 success points.")
        if k == E.Y_HULL or k == E.Y_CREW and {E.Y_CREW, E.Y_CARGO} <= self.struck[i]:      # with both gone, a hit there reaches the hull
            ship["hull"] += 1; lines.append("Every maneuver limit drops to -1, and none can go past 4.")
            if k == E.Y_HULL: head = f"{n}'s hull is badly damaged"
        if e["hazard_dice"]:
            lines.append(f"Hazard roll: 1d6 is {e['hazard_dice']}, and {e['hazard_mod']} makes {e['hazard_dice'] + e['hazard_mod']}. Below 0 starts a fire or a radiation leak.")
            if e["hazard"] == 1: ship["fire"] += e["amount"]; head += ", and a fire starts"; lines.append(f"The fire does {e['amount']:,} base damage each round, a quarter of the weapon's, until it is put out.")
            elif e["hazard"] == 2: head += ", and radiation leaks"; lines.append(f"The leak has Intensity {e['amount']}.")
        if k in (E.Y_CREW, E.Y_CARGO): self.struck[i].add(k)
        self.add(self.phase, "failure", i, head, [], lines, "end" if e["state"] == 1 else "bad")

    def battery_mates(self, w):
        mine = self.W[self.W[:, E.W_SHIP] == self.W[w, E.W_SHIP], E.W_BAT]
        return len(set(mine.tolist())) > 1 and (mine == self.W[w, E.W_BAT]).sum() > 1

    def on_wounded(self, e):
        i = e["ship"]; who = self.gun(e["gun"]).split(" (")[0].lower() if e["gun"] >= 0 else POST[e["post"]]; cause = e["intensity"]
        r = roll("CON", e["dice"], [("CON 12", 2), ("Radiation", -(cause // 10))]); self.check(r, e["margin"], "a CON roll")
        self.add(self.phase, "wounded", i, f"{self.names[i]}'s {who} is hurt: -{e['loss']} on every roll", [r], ["Wounds do not add up. The worst one counts, and it lasts the whole fight."], "bad")

    def on_burning(self, e):
        d = roll("Damage", e["dice"], [("Fire", 4)]); d["need"] = None; self.source = -1; self.phase = 0
        self.add(0, "burning", e["ship"], f"The fire aboard {self.names[e['ship']]} does {e['total']:,} damage", [d], [f"{e['fire']:,} base damage. It burns inside the ship, so power fields, armor and Buffer Points do not help."], "bad")

    def on_fix(self, e):
        i = e["ship"]; n = self.names[i]; w = e["what"]; what = ("", "the fire", "the engine", "the sensors", "the guns")[w]; left = e["left"]
        r = roll("Damage control", e["dice"], [("Skill", e["bonus"]), ("Captain", e["lent"])]); self.check(r, e["margin"], "damage control")
        if w == 1: self.ships[i]["fire"] = left
        if w == 2: self.ships[i]["engine"] = int(left > 0)
        done = f"{n}'s engineer puts the fire out" if w == 1 else f"{n}'s engineer restarts {what}"
        head = done if not left else f"{n}'s engineer works on {what}: " + (f"{left:,} damage a round left" if w == 1 else f"{left} points to go")
        self.add(1, "fix", i, head, [r], ["Each success point takes 50 off a fire." if w == 1 else "Success points add up from round to round.", "It takes the engineer's whole round. Disruption does not affect this roll."], "good" if r["ok"] else "bad")

    def on_lasting(self, e):
        i = e["ship"]; r = roll("Engineering", e["dice"], [("Skill", e["bonus"]), ("Severity", e["mod"])] + eased(e["mod"], e["eased"], int(self.S[i, E.ENG_LV]))); self.check(r, e["margin"], "a repair check")
        self.ships[i]["lasting"] = e["stuck"]
        self.add(self.phase, "lasting", i, f"{self.names[i]}'s engineer " + ("finds damage that cannot be repaired in this fight" if e["stuck"] else "can repair it all"), [r], ["If the roll fails, the last 8 disruption stay."], "bad" if e["stuck"] else "good")

    def on_part_hit(self, e):
        i = e["ship"]; n = self.names[i]; part = SYSTEM[self.S[i, E.EXPOSE]]; self.ships[i]["field"] = e["field"]; rs = []; lines = []
        for k, what in (("field_took", "Power field absorbs"), ("armor_took", "Its armor stops")):
            if e[k]: lines.append(f"{what} {e[k]:,}.")
        lines.append(f"{e['took']:,} DP lost, which makes {e['lost']:,} of its {self.S[i, E.EXP_DP]:,}.")
        if e["dice"] >= 0: r = roll("Component", e["dice"], [("CON 12", int(self.G[E.G_STRUCT])), ("Badly damaged", e["mod"])]); self.check(r, e["margin"], "a component roll"); rs.append(r)
        if e["out"]:
            lines.append("It cannot be restarted, and the ship makes a Light Damage roll.")
            if self.S[i, E.EXPOSE] == E.Y_ENGINE: self.ships[i]["engine"] = 1
        self.add(3, "part_hit", i, f"The shot destroys {n}'s {part}" if e["out"] else f"The shot hits {n}'s {part}", rs, lines, "bad")

    def check(self, r, margin, what):
        """The modifiers told should add up to the engine's margin."""
        if r["by"] != margin: self.problems.append(f"Round {self.round}: {what} gives {r['by']}, the engine has {margin}")

    def on_overrun(self, e):
        a, b = self.names[e["ship"]], self.names[e["target"]]
        self.add(2, "overrun", None, f"{a} flies past {b}: {e['range'] * 100} km apart", lines=[f"The 1d6-1 roll is {e['dice']}, times 100 km.", "Both ships may fire before it leaves. A gun that fires now cannot fire again this round."])

    # ---- fire ----------------------------------------------------------------
    def on_decoyed(self, e):
        i = e["ship"]
        if e["gone"]: self.ships[i]["decoy"] = 0
        self.add(3, "decoyed", i, f"That shot hits {self.names[i]}'s decoy instead and destroys it" if e["gone"] else f"{self.names[i]}'s decoy does not draw that shot",
                 lines=[f"{self.gun(e['gun'])} could not tell them apart. The 1d6 roll is {e['die']}, and 1 to {self.G[E.G_DECOY]} hits the decoy."], tone="good" if e["gone"] else "")

    def on_resist(self, e):
        i, t, w, kind, level = e["ship"], e["target"], e["gun"], e["effect"], e["level"]; n = self.names[t]; ship = self.ships[t]; virus = kind <= E.R_SYSTEMS
        flaw = int(self.S[t, E.OLD if virus else E.SOFT])
        r = roll("Resistance", e["dice"], [(f"Resistance {e['value']:,} against Intensity {e['intensity']:,}", e["mod"]), ("Sensor operator" if virus else "Structure", e["skill"] + flaw), ("Old computers" if virus else "Weak frame", -flaw)])
        if r["by"] != e["margin"]: self.problems.append(f"Round {self.round}: a Resistance Roll gives {r['by']}, the engine has {e['margin']}")
        lines = ["Resistance is DP plus Buffer Points left, and any protection the ship has. Lost DP, armor and power fields make no difference.",
                 "Failing by 1 to 3 is Standard, 4 to 6 Major, 7 to 9 Critical, and 10 or more Catastrophic."]
        what = "The parasite" if w < 0 else f"The {E.EFFECTS[kind]}" if kind not in (E.R_GUNS, E.R_BLIND, E.R_HEAVY) else "The EMP"
        gun = self.gun(e["struck"]) if e["struck"] >= 0 else ""
        if not level: head = f"{n} shakes off {what[0].lower() + what[1:]}"
        elif kind == E.R_TARGETING:
            stays = level % 2 == 0; mine = [q for q in range(len(self.W)) if self.W[q, E.W_SHIP] == t]
            if stays:
                for q in ([e["struck"]] if level == 2 else mine):
                    if q >= 0: self.jinx[q] = 1
            head = f"{what} gives " + (f"{n}'s {gun} -1" if level <= 2 and gun else f"{n}'s gunners -1" if level > 2 else f"{n} nothing new to deal with") + (" until it is cleared" if stays else " through next round")
        elif kind == E.R_SYSTEMS: ship["virus"] = max(ship["virus"], level); head = f"{what} gives {n} -{ship['virus']} on every roll until it is cleared"
        elif kind in (E.R_TRACTOR, E.R_HARPOON):
            ship["grip"] = max(ship["grip"], level); head = f"{what} holds {n}: {GRIP[ship['grip']]}"; lines += GRIPPED[1:ship["grip"] + 1]
            if kind == E.R_HARPOON: lines.append("While the cable holds, neither ship can move away from the other.")
        elif kind == E.R_GUNS:
            if gun: self.weak[e["struck"]] = level
            head = f"{what} leaves {n}'s {gun} {WEAK[level]}" if gun else f"{what} finds no gun it can hurt further on {n}"
        elif kind == E.R_BLIND:
            ship["blind"] = max(ship["blind"], level); b = ship["blind"]; head = f"{what} hurts {n}'s sensors: {STEP[b]}"
            lines.append(f"Sensor rolls take -{2 * b}, and its gunners -{b} beyond the same tick." + (" Its electronics do not work." if b == 4 else ""))
        else:
            ship.update(dis=e["dis"], state=e["state"]); head = f"{what} causes {n} {4 * level + int(self.S[t, E.BRITTLE])} disruption" + (". It is out of the fight" if e["state"] == 1 else "")
        self.add(3 if w >= 0 else 0, "resist", t, head, [r], [f"Result: {RESULT[level]}."] + lines, "good" if not level else "end" if e["state"] == 1 else "bad")

    def on_held(self, e):
        i = e["ship"]
        self.add(1, "held", i, f"{self.names[e['by']]}'s {self.gun_name[e['gun']]} holds {self.names[i]}" + (f", which loses {e['lost']} success point{'' if e['lost'] == 1 else 's'} of movement" if e["lost"] else ""), lines=GRIPPED[1:e["level"] + 1], tone="bad")

    def on_release(self, e):
        i = e["ship"]; self.ships[i]["grip"] = 0
        self.add(2 if self.steps[-1]["r"] == self.round and self.steps[-1]["p"] else 0, "release", i, f"{self.names[self.W[e['gun'], E.W_SHIP]]}'s {self.gun_name[e['gun']]} loses its hold on {self.names[i]}", tone="good")

    def on_free(self, e):
        i = e["ship"]; n = self.names[i]; w = e["gun"]; left = e["left"]
        r = roll("Engineering", e["dice"], [("Skill", e["bonus"])] + self.sick(i, e["dis"]) + eased(-e["dis"], e["eased"], int(self.S[i, E.ENG_LV])) + [("Captain", e["lent"])])
        if r["by"] != e["margin"]: self.problems.append(f"Round {self.round}: breaking free gives {r['by']}, the engine has {e['margin']}")
        if e["what"] == 0: self.ships[i]["grip"] = left; what = f"{self.names[self.W[w, E.W_SHIP]]}'s {self.gun_name[w]}"; head = f"{n} breaks free of {what}" if not left else f"{n}'s engineer loosens the hold of {what}: {GRIP[left]}"
        elif e["what"] == 1: self.weak[w] = left; head = f"{n}'s engineer repairs {self.gun(w)}: {WEAK[left]}"
        else: self.ships[i]["blind"] = left; head = f"{n}'s engineer repairs the sensors: " + ("they work again" if not left else STEP[left])
        if not r["ok"]: head = f"{n}'s engineer fails to " + ("break the ship free" if e["what"] == 0 else f"repair {self.gun(w)}" if e["what"] == 1 else "repair the sensors")
        self.add(1, "free", i, head, [r], ["A success undoes one step, and another for every 3 points it is made by. It takes the engineer's whole round."], "good" if r["ok"] else "bad")

    def on_purge(self, e):
        i = e["ship"]; self.ships[i]["virus"] = e["left"]
        for w in range(len(self.W)):
            if self.W[w, E.W_SHIP] == i: self.jinx[w] = 0
        self.add(1, "purge", i, f"{self.names[i]}'s sensor operator clears a virus" + (f". The systems virus is down to -{e['left']}" if e["left"] else ""), lines=["The sensor roll clears any targeting virus. It takes 1 off a systems virus, and 1 more for every 3 points it is made by."], tone="good")

    def on_softkill(self, e):
        i = e["ship"]; emp = -2 * self.ships[i]["blind"]; soft = int(self.G[E.G_SOFT])
        r = roll("ECM on a missile (Sensor operations)", e["dice"], self.sensing(i, e["bonus"]) + [("Missile", soft)] + self.sick(i, e["dis"]) + [("EMP", emp), ("Enemy jammer", -e["jam"])]
                 + eased(soft + emp - e["dis"] - e["jam"], e["eased"], int(self.S[i, E.SENS_LV])), 10 + e["need"])
        if r["by"] != e["margin"] - e["need"]: self.problems.append(f"Round {self.round}: ECM on a missile gives {r['by']}, the engine has {e['margin'] - e['need']}")
        if r["ok"]: self.missiles.pop(e["slot"], None)
        self.add(3, "softkill", i, f"{self.names[i]}'s ECM {'blinds a missile' if r['ok'] else 'fails to blind a missile'}", [r],
                 [f"The roll must be made by {e['need']}, the missile's targeting score. Each try costs 5 REA."], "good" if r["ok"] else "bad")

    def on_flare(self, e):
        i = e["ship"]; emp = -2 * self.ships[i]["blind"]
        r = roll("Flare (Sensor operations)", e["dice"], self.sensing(i, e["bonus"]) + [("Flare", int(self.G[E.G_FLARE]))] + self.sick(i, e["dis"]) + [("EMP", emp), ("Enemy jammer", -e["jam"])] + eased(emp - e["dis"] - e["jam"], e["eased"], int(self.S[i, E.SENS_LV])), 10 + e["need"])
        if r["by"] != e["margin"] - e["need"]: self.problems.append(f"Round {self.round}: a flare gives {r['by']}, the engine has {e['margin'] - e['need']}")
        if r["ok"]: self.missiles.pop(e["slot"], None)
        self.add(3, "flare", i, f"{self.names[i]}'s flare {'draws a missile away' if r['ok'] else 'fails to fool a missile'}", [r],
                 [f"The roll must be made by {e['need']}, the missile's targeting score. {e['left']} flare{'' if e['left'] == 1 else 's'} left."], "good" if r["ok"] else "bad")

    def on_hold(self, e):
        i = e["ship"]; w = e["gun"]
        why = {E.H_RECHARGE: ("not ready" if self.round <= self.G[E.G_COLD] and self.S[i, E.SIDE] else "recharging") + f" until round {e['value']}", E.H_RANGE: f"out of range at {ticks(e['value'])}, and it reaches {e['need']}",
               E.H_AMMO: "out of ammunition", E.H_TARGET: "it has no target", E.H_REA: "no REA left to fire", E.H_PASSED: "it already fired as the ships passed",
               E.H_LOCK: f"no lock on the stealth hull, which takes a sensor roll made by {e['need']}",
               E.H_REACH: f"out of range at {dist(e['value'])}, and it reaches {dist(e['need'])}", E.H_DOWN: {1: "energy weapons need the engine", 2: "System Failure has shut it down"}.get(e["value"], "an EMP has shut it down"),
               E.H_HELD: "something already holds the target",
               E.H_SAVE: f"the captain is saving it at {ticks(e['value'])}",
               E.H_HIDE: "the captain wants to stay hidden or go dark again", E.H_POWER: "the engine boost takes all the power", E.H_CROWD: "a bloom there would hit as many friends as enemies",
               E.H_POOR: f"the best shot is {e['value']:+d}, and {e['need']:+d} is the least worth taking"}[e["reason"]]
        self.add(3, "hold", i, f"{self.names[i]}, {self.gun(w)} holds fire: {why}", tone="quiet")

    def on_shot(self, e):
        i, t, w = e["ship"], e["target"], e["gun"]; lv = int(self.W[w, E.W_GUN_LV]); fall = int(self.W[w, E.W_FALL]); fall = -4 * max(0, e["km"] // 1000 - fall) if fall else 0
        old = " against old computers" if self.S[i, E.OLD] else ""
        raw = e["range_mod"] + e["suite"] - e["dis"] + e["jinx"] + e["blur"] - e["defense"] + e["ecm"] + e["hide"] + e["called"] + e["leak"]
        r = roll("To hit", e["dice"], [("Skill", e["skill"]), (f"Range {dist(e['km'])}", e["range_mod"]), ("Bursts spread out", fall), ("Sensor Suite", e["suite"] - fall), ("Leaky engines", e["leak"])] + self.sick(i, e["dis"]) + [("Targeting virus", e["jinx"]), ("Sensors hurt by EMP", e["blur"]), (f"{self.names[t]}'s Defense", -e["defense"]), ("ECM" + old, e["ecm"]), ("Stealth hull" + old, e["hide"]), ("Aimed at a component", e["called"])]
                 + eased(raw, e["eased"], lv) + [("Weapon", e["bonus"]), ("Offense", e["offense"]), ("Aim", e["aim"]), ("Captain", e["lent"]), ("Converging courses", e["closing"]), ("Defense radar", e["radar"]), ("Spread fire", e["spread"]), ("Weak power plant", e["strain"])])
        if r["by"] != e["margin"]: self.problems.append(f"Round {self.round}: a shot's modifiers give {r['by']}, the engine has {e['margin']}")
        self.add(3, "shot", i, f"{self.names[i]}, {self.gun(w)} fires at {self.names[t]} and {'hits by ' + str(r['by']) if r['ok'] else 'misses by ' + str(-r['by'])}",
                 [r], [f"Range penalty is -1 per {self.W[w, E.W_KM]:,} km."] + ([f"The Capacitor Grid puts {e['charge']} points into this shot."] if e["charge"] else [])
                 + ([f"Spread fire hits more easily, but does {self.W[w, E.W_SPREAD]}% damage."] if e["spread"] else []), "good" if r["ok"] else "bad")

    def on_dodge(self, e):
        i = e["ship"]; miss = e["needed"] < 0
        r = roll("Pilot", e["dice"], [("Skill", e["bonus"])] + self.sick(i, e["dis"]) + eased(-e["dis"], e["eased"], int(self.S[i, E.PILOT_LV])) + [("Glowing gun", e["glow"])], 10 + max(0, e["needed"]))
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
        self.add(3 if e["gun"] >= 0 else 0, "damage", e["ship"], f"{self.names[e['ship']]}, {self.gun(e['gun'])} does {e['total']:,} damage before defenses", rs, lines)
        self.source = e["gun"]; self.phase = 3 if e["gun"] >= 0 else 0

    def on_hit(self, e):
        i = e["ship"]; n = self.names[i]; ship = self.ships[i]; dp = int(self.S[i, E.DP]); loose = int(self.S[i, E.BRITTLE]); lines = []; rs = []
        for k, what in (("field_took", "Power field absorbs"), ("armor_took", "Armor stops"), ("bp_took", "Buffer Points absorb")):
            if e[k]: lines.append(f"{what} {e[k]:,}.")
        ship.update(bp=e["bp"], field=e["field"], lost=ship["lost"] + e["dp_took"], dis=ship["dis"] + e["disruption"], state=e["state"])
        if ship["lost"] != e["dp_lost"]: self.problems.append(f"Round {self.round}: {n} should have lost {ship['lost']}, the engine has {e['dp_lost']}")
        if not e["damage"] and not e["dp_took"] and e["inside"]: lines.append("Losing the component shakes the whole ship.")
        elif not e["dp_took"]:
            self.add(self.phase, "hit", i, f"{n}'s defenses stop it all", lines=lines, tone="quiet"); return
        if e["dp_took"]: lines.append(f"{e['dp_took']:,} DP lost. That makes {e['dp_lost']:,} of {dp:,}.")
        if e["dp_took"]: lines.append(f"The hit did {SIZE[e['size']]}, and the ship was {CONDITION[e['condition']].replace('Structural Damage', 'structural damage') if e['condition'] == 0 else 'at ' + CONDITION[e['condition']]}.")
        if e["row"]:
            r = roll("Structure", e["dice"], [("Ship", int(self.G[E.G_STRUCT])), ("Weak frame", -int(self.S[i, E.SOFT])), ("Badly damaged", -2 if e["condition"] >= 2 else 0)]); rs.append(r)
            lines.append(f"{e['margin']:+d} on the {ROW[e['row']]} row: {EFFECT[e['disruption'] - loose * (e['disruption'] > 0)]}" + (f", {e['disruption']} disruption." if e["disruption"] else "."))
            if e["gambled"]: lines[-1] = f"{e['margin']:+d} on the {ROW[e['row']]} row: {EFFECT[e['gambled'] - loose]}. The captain takes a System Failure roll in place of {e['gambled']} disruption."
        else: lines.append("Too small to need a Structure Roll.")
        if loose and (e["disruption"] or e["gambled"]): lines.append(f"Loose wiring adds {loose} of that.")
        head = (f"{n} loses {e['dp_took']:,} DP" if e["dp_took"] else f"{n} is shaken by the loss") + (f" and takes {e['disruption']} disruption" if e["disruption"] else "")
        if e["state"] == 1: head += ". It is out of the fight"
        self.add(self.phase, "hit", i, head, rs, lines, "end" if e["state"] == 1 else "bad")

    def on_lock(self, e):
        i, w = e["ship"], e["gun"]; raw = e["range_mod"] - e["dis"] + e["jinx"] + e["blur"] + e["ecm"]
        r = roll("Lock on", e["dice"], [("Skill", e["skill"]), (f"Range {ticks(e['distance'])}", e["range_mod"])] + self.sick(i, e["dis"]) + [("Targeting virus", e["jinx"]), ("Sensors hurt by EMP", e["blur"]), ("ECM", e["ecm"])]
                 + eased(raw, e["eased"], int(self.W[w, E.W_GUN_LV])) + [("Aim", e["aim"])])
        if r["by"] != e["margin"]: self.problems.append(f"Round {self.round}: a lock-on gives {r['by']}, the engine has {e['margin']}")
        self.add(3, "lock", i, f"{self.names[i]}, {self.gun(w)} {'locks on to' if r['ok'] else 'fails to lock on to'} {self.names[e['target']]}", [r],
                 ["The target's Defense does not matter to a missile."] + ([] if r["ok"] else ["The missile stays aboard."]), "good" if r["ok"] else "bad")

    def on_launch(self, e):
        self.missiles[e["slot"]] = dict(target=e["target"], by=e["ship"], d=e["distance"], dmg=e["damage"])
        self.add(3, "launch", e["ship"], f"{self.names[e['ship']]}, {self.gun(e['gun'])} launches at {self.names[e['target']]}",
                 lines=[f"{ticks(e['distance'])} to go, " + (f"a parasite with Intensity {e['damage']:,}" if e["parasite"] else f"{e['damage']:,} base damage") + f". {e['left']} left aboard."])

    def on_screen(self, e):
        i = e["ship"]; r = roll("Missile screen", e["dice"], [("Screen", e["bonus"]), ("Missile is hard to hit", e["penalty"])])
        if r["by"] != e["margin"]: self.problems.append(f"Round {self.round}: a missile screen gives {r['by']}, the engine has {e['margin']}")
        if r["ok"]: self.missiles.pop(e["slot"], None)
        self.add(2, "screen", i, f"{self.names[i]}'s missile screen {'stops a missile' if r['ok'] else 'lets a missile through'}", [r], [f"It can try for {e['left']} more this round."], "good" if r["ok"] else "bad")

    def on_stripped(self, e):
        i = e["ship"]; self.ships[i]["field"] = e["left"]
        self.add(3, "stripped", i, f"{self.names[i]}'s power field loses {e['lost']:,} more", lines=[f"{self.names[e['by']]}'s {self.gun(e['gun'])} tears it down. {e['left']:,} left."], tone="bad")

    def on_intercept(self, e):
        raw = e["range_mod"] - e["dis"] + e["jinx"]
        r = roll("To hit the missile", e["dice"], [("Skill", e["skill"]), (f"Range {dist(e['km'])}", e["range_mod"])] + self.sick(e["ship"], e["dis"]) + [("Targeting virus", e["jinx"])]
                 + eased(raw, e["eased"], int(self.W[e["gun"], E.W_GUN_LV])) + [("Offense", e["offense"]), ("Point defense", int(self.W[e["gun"], E.W_PD])), ("Missile is hard to hit", e["penalty"] - int(self.W[e["gun"], E.W_PD])), ("Defense radar", e["radar"]), ("Weak power plant", e["strain"])])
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
