"""Finds how each side should fly, by letting them take turns improving against each other.

A plan gives a captain's orders for each situation: range to hold, posture, success points
to keep back from movement, gunnery, engineer action, the worst shot a slow weapon takes, and
(for a ship allowed to run) how much damage makes it break off, and which
missiles to shoot down, how much disruption makes the engineer stop to repair, whose roll the
captain helps, when to launch missiles, which missiles are worth a flare, and whether a pilot
flying alone saves REA to dodge, which jobs the sensor operator spends REA on, when the
engineer breaks the ship free of a tractor beam, a harpoon or an EMP, whether to ram or board an
enemy at 0 km, when to gamble on a System Failure roll, when to restart a failed system, and
whether to aim at an exposed component. A captain who orders Hard Burns also picks how far off the
wanted range is worth one, since the fuel only allows a few.
A fixed plan uses the same orders all fight. An adaptive plan has separate orders for each
situation (even, enemy disrupted, I am disrupted, and weapons recharging on either side),
and the captain re-reads the situation every round.

Each side in turn searches for the best answer to what the other does, and adds it to its list
of plans. Where one plan beats a second, which beats a third, which beats the first, no single
plan is best and a captain should mix them; `balance` works out how often to use each. The
search stops when neither side can find a better answer. It finds the best play of this kind,
which is not a proof that no cleverer play exists.
"""
import numpy as np
import engine as E

RANGES = [0, 1, 2, 3, 4, 5, 6, 8, 10, 13]


def options(S, W, group):
    """What each order may be set to for one group of ships."""
    i = int(np.flatnonzero(S[:, E.GROUP] == group)[0]); s = S[i]
    mine = W[W[:, E.W_SHIP] == i]
    eng = [E.E_BOOST, E.E_NONE]; burns = bool(s[E.ENG_LV]) and not s[E.STATION]
    if s[E.FLYWHEEL]: eng += [E.E_FLY, E.E_FLY2]
    if s[E.RECHARGE] and s[E.FIELD]: eng.append(E.E_SHIELD)
    if s[E.CAPACITOR] and mine[:, E.W_ENERGY].any(): eng.append(E.E_WEAPON)
    if burns: eng.append(E.E_BURN)
    rof2 = len(mine) and mine[:, E.W_ROF].max() > 1 and mine[:, E.W_REA].max() >= 10
    foe = W[np.isin(W[:, E.W_SHIP], np.flatnonzero(S[:, E.SIDE] != s[E.SIDE]))]
    hits = lambda *kinds: bool(len(foe)) and bool(np.isin(foe[:, E.W_EFFECT], kinds).any())
    virus = hits(E.R_TARGETING, E.R_SYSTEMS)
    return {E.P_RANGE: RANGES + ([30] if s[E.GOAL] == E.ESCAPE else []),
            E.P_POST: [E.OFFENSE, E.DEFENSE, E.BALANCED],
            E.P_RESERVE: [0, 2, 4, 6],
            E.P_GUN: [E.VOLLEY, E.AIM] if rof2 else [E.VOLLEY],
            E.P_ENG: eng,
            E.P_MIN: [-10, -5, -2, 1, 4] if len(mine) and (mine[:, E.W_COOL] + mine[:, E.W_AMMO]).any() else [-10],
            E.P_RUN: [E.NEVER, 200, 150, 100, 67, 33, 1] if s[E.GOAL] == E.CRIPPLE_OR_RUN else [E.NEVER],
            E.P_PD: [0, 1000, 10**9] if len(foe) and foe[:, E.W_LAUNCH].any() else [0],
            E.P_FIX: [1, 5, 9, E.NEVER],
            E.P_CAPT: [E.TO_GUNNER, E.TO_PILOT, E.TO_ENGINEER] + ([E.TO_SENSORS] if s[[E.SUITE, E.ECM, E.JAMMER, E.DECOYS]].any() or S[S[:, E.SIDE] != s[E.SIDE], E.STEALTH].any() or virus else []) if s[E.CAPT_LV] else [E.TO_PILOT],
            E.P_LAUNCH: ([E.LAUNCH, E.HOLD, E.CLOSE] + ([E.ROCKETS_FIRST] if s[E.MISSILES] and s[E.ROCKETS] else [])
                         if mine[:, E.W_SALVO].any() or s[E.MISSILES] + s[E.ROCKETS] + s[E.PARASITES] and mine[:, E.W_LAUNCH].any() else [E.LAUNCH]),
            E.P_FLARE: [0, 1000, 10**9] if s[E.FLARES] and len(foe) and foe[:, E.W_LAUNCH].any() else [0],
            E.P_SOLO: [E.FIRE_FIRST, E.DODGE_FIRST] if s[E.SOLO] else [E.FIRE_FIRST],
            E.P_SENSE: sensor_jobs(s, len(foe) and foe[:, E.W_LAUNCH].any(), virus),
            E.P_FREE: [E.FREE_FIRST, E.REPAIR_FIRST, E.NEVER_FREE] if hits(E.R_TRACTOR, E.R_HARPOON, E.R_GUNS, E.R_BLIND) else [E.FREE_FIRST],
            E.P_TOUCH: ([E.GRAPPLE_ON, E.GRAPPLE_TIGHT] if s[E.GOAL] == E.BOARD else []) + [E.KEEP_CLEAR, E.RAM],
            E.P_GAMBLE: [E.LAST_RESORT, E.NO_GAMBLE, E.GAMBLE_EARLY],
            E.P_REBOOT: [E.REBOOT_FIRST, E.MEND_FIRST, E.NO_REBOOT] if s[E.ENG_LV] else [E.REBOOT_FIRST],
            E.P_BURN: list(range(len(E.BURN_AT))) if burns else [0],
            E.P_SPREAD: [-99, -5, -3, -1, 1, 3, 99] if len(mine) and mine[:, E.W_SPREAD].any() else [-99],
            E.P_STYLE: [0, 1, 2] if s[E.DARK] else [0],
            E.P_GIVE: [0, 1] if s[E.LINK] else [0],
            E.P_PART: [E.AT_HULL, E.AT_PART] if len(mine) and S[S[:, E.SIDE] != s[E.SIDE], E.EXPOSE].any() else [E.AT_HULL]}


def sensor_jobs(s, missiles, virus=False, G=E.DEFAULT_SETTINGS):
    """The sets of jobs a sensor operator has the REA for. Doing less is only an option if the REA or a decoy may be better saved.
    Clearing a virus comes first and only costs REA while there is one, so it can go with any set."""
    jobs = [j for j, c in ((E.J_SUITE, E.SUITE), (E.J_ECM, E.ECM), (E.J_JAM, E.JAMMER), (E.J_DECOY, E.DECOYS), (E.J_RADAR, E.RADAR), (E.J_DARK, E.DARK)) if s[c]]
    room = (s[E.PILOT_REA] - 5) // 5 * 5 if s[E.SOLO] else s[E.SENS_REA]
    cost = lambda m: sum(E.job_cost(j, G) for j in jobs if m & j)
    sets = [m for m in (sum(j for k, j in enumerate(jobs) if n >> k & 1) for n in range(1 << len(jobs))) if cost(m) <= room]
    full = [m for m in sets if not any(m & j == 0 and m | j in sets for j in jobs)]
    less = s[E.SOLO] or s[E.DARK] or (missiles and (s[E.FLARES] or s[E.ECM]))
    keep = [m for m in sets if less or m in full or (not m & E.J_DECOY and m | E.J_DECOY in full)]
    keep.sort(key=lambda m: (-bin(m).count("1"), m))
    return [m + v for v in ((E.J_PURGE, 0) if virus else (0,)) for m in keep or [0]]


def situations(S, W):
    """Which situations can come up, for each side."""
    slow = [bool((W[np.isin(W[:, E.W_SHIP], np.flatnonzero(S[:, E.SIDE] == k))][:, [E.W_COOL, E.W_AMMO]] > 0).any()) for k in (0, 1)]
    res = []
    for k in (0, 1):
        res.append([c + 3 * a + 6 * b for b in range(1 + slow[1 - k]) for a in range(1 + slow[k]) for c in range(3)])
    return res


class Match:
    def __init__(self, S, W, G=None, forced=None, seed=1):
        self.S, self.W = S, W
        self.G = E.DEFAULT_SETTINGS.copy() if G is None else G
        self.search_G = self.G.copy()         # searching stops fights sooner; the final result does not
        self.search_G[E.G_MAX] = min(40, self.G[E.G_MAX])
        self.forced = forced or {}            # {group: {order: value}} fixed by the user
        self.n_groups = int(S[:, E.GROUP].max()) + 1
        self.side_groups = [sorted(set(S[S[:, E.SIDE] == k, E.GROUP].tolist())) for k in (0, 1)]
        self.opts = [options(S, W, g) for g in range(self.n_groups)]
        if not self.G[E.G_GAMBLE]:            # with nothing to gamble on, nothing to restart either, unless a component can be shot away
            for o in self.opts: o[E.P_GAMBLE] = [E.NO_GAMBLE]; o[E.P_REBOOT] = [E.REBOOT_FIRST]
        if not self.G[E.G_ATTACK] and not np.isin(S[:, E.GOAL], (E.ESCAPE, E.CRIPPLE_OR_RUN)).any():      # nobody to chase, so nothing to burn for
            for o in self.opts: o[E.P_ENG] = [v for v in o[E.P_ENG] if v != E.E_BURN]; o[E.P_BURN] = [0]
        for g, f in self.forced.items():
            for o, v in f.items(): self.opts[g][o] = [v]
        self.sits = situations(S, W)
        self.seed = seed

    def start_plan(self):
        p = np.zeros((self.n_groups, E.SITUATIONS, len(E.PLAN)), np.int64)
        for g in range(self.n_groups):
            for o in range(len(E.PLAN)): p[g, :, o] = self.opts[g][o][0]
            goal = self.S[self.S[:, E.GROUP] == g][0, E.GOAL]
            if E.P_RANGE not in self.forced.get(g, {}):
                p[g, :, E.P_RANGE] = 30 if goal == E.ESCAPE else 0 if goal == E.BOARD else 1
        return p

    def hit_and_run(self, k):
        """Opening ideas for slow weapons: come in to fire, back off while they recharge."""
        if not any(s % 6 >= 3 for s in self.sits[k]): return []
        plans = []
        for near in (2, 4, 8):
            p = self.start_plan(); p[:, :, E.P_RANGE] = near
            for s in range(E.SITUATIONS):
                if s % 6 >= 3: p[:, s, E.P_RANGE] = 13; p[:, s, E.P_POST] = E.DEFENSE
            plans.append(self.allowed(p))
        return plans

    def close_in(self, k):
        """Opening ideas for contact: get to 0 km to ram or, for a ship out to board, to grapple. Only worth it with everything set for it."""
        plans = []
        for touch in (E.RAM, E.GRAPPLE_ON):
            p = self.start_plan(); able = [g for g in self.side_groups[k] if touch in self.opts[g][E.P_TOUCH]]
            for g in able: p[g, :, E.P_RANGE] = 0; p[g, :, E.P_POST] = E.OFFENSE; p[g, :, E.P_TOUCH] = touch
            if able: plans.append(self.allowed(p))
        return plans

    def borrow(self, k, plan):
        """The enemy's orders in `plan`, as side k's own: a captain may copy what works for the other side."""
        p = plan.copy(); theirs = self.side_groups[1 - k]
        for i, g in enumerate(self.side_groups[k]): p[g] = plan[theirs[i % len(theirs)]]
        return self.allowed(p)

    def allowed(self, plan):
        """A plan from another battle, with any order these ships cannot carry out replaced."""
        p = plan.copy()
        for g in range(self.n_groups):
            for o in range(len(E.PLAN)):
                bad = ~np.isin(p[g, :, o], self.opts[g][o]); p[g, bad, o] = self.opts[g][o][0]
        return p

    def merge(self, a, b):
        """Side 0's orders from a, side 1's from b."""
        p = a.copy(); p[self.side_groups[1]] = b[self.side_groups[1]]
        return p

    def runs_long(self, a, b):
        """Whether over 5% of the fights with these plans end after the round where practice fights stop, so that practice misjudges them."""
        cap = int(self.search_G[E.G_MAX])
        return cap < self.G[E.G_MAX] and E.simulate(400, self.seed, self.S, self.W, self.merge(a, b)[None], self.G)[1][cap + 1:-1].sum() > 20

    def score(self, k, plan, foes, n, seed):
        """Chance that side k reaches its goal, flying `plan` against a mix of enemy plans."""
        stack = np.stack([self.merge(plan, f) if k == 0 else self.merge(f, plan) for f in foes])
        w = E.simulate(n, seed, self.S, self.W, stack, self.search_G)[0]
        return (w[1 + k] + w[3] / 2) / n      # driving the enemy off, or getting away, is half a win

    def improve(self, k, plan, foes, adaptive, quick, careful, seed):
        """Best response for side k: change one order at a time while it helps."""
        best = plan.copy(); base = None
        def attempt(cands):
            nonlocal best, base
            if not cands: return False
            # weed out poor choices cheaply, then compare the best few carefully
            for n, keep in ((quick // 4, 8), (quick, 3)):
                sc = [self.score(k, c, foes, n, seed) for c in cands]
                cands = [cands[j] for j in np.argsort(sc)[::-1][:keep]]
            if base is None: base = self.score(k, best, foes, careful, seed + 7_000_000)
            sc = [self.score(k, c, foes, careful, seed + 7_000_000) for c in cands]
            j = int(np.argmax(sc))
            if sc[j] > base + 0.35 / careful ** 0.5:
                best, base = cands[j], sc[j]; return True
            return False
        def shuffled(g, block, count, orders):
            """Plans with several orders changed at once, for choices that only pay off together."""
            cands = []
            for _ in range(count):
                c = best.copy()
                free = [o for o in range(len(E.PLAN)) if len(self.opts[g][o]) > 1]
                for o in rng.permutation(free)[:orders]: c[g, block, o] = rng.choice(self.opts[g][o])
                cands.append(c)
            return cands
        rng = np.random.default_rng(seed)
        passes = 2 if not adaptive else 1
        for _ in range(passes):
            changed = False
            for g in self.side_groups[k]:
                o = self.opts[g]
                changed |= attempt(shuffled(g, slice(None), 80, len(E.PLAN)))
                blocks = [slice(None)] if not adaptive else self.sits[k]
                for b in blocks:
                    cands = []
                    for r in o[E.P_RANGE]:
                        for q in o[E.P_POST]:
                            c = best.copy(); c[g, b, E.P_RANGE] = r; c[g, b, E.P_POST] = q
                            if (c != best).any(): cands.append(c)
                    changed |= attempt(cands)
                    changed |= attempt(shuffled(g, b, 40, 3))
                    for x in (E.P_RESERVE, E.P_GUN, E.P_ENG, E.P_MIN, E.P_RUN, E.P_PD, E.P_FIX,
                              E.P_CAPT, E.P_LAUNCH, E.P_FLARE, E.P_SOLO, E.P_SENSE, E.P_FREE, E.P_TOUCH, E.P_SPREAD, E.P_STYLE, E.P_GIVE):
                        cands = []
                        for v in o[x]:
                            for at in o[E.P_BURN] if x == E.P_ENG and v == E.E_BURN else (None,):      # a Hard Burn is judged with when to make it
                                c = best.copy(); c[g, b, x] = v
                                if at is not None: c[g, b, E.P_BURN] = at
                                if (c != best).any(): cands.append(c)
                        changed |= attempt(cands)
                for x in (E.P_GAMBLE, E.P_REBOOT, E.P_PART):      # these hardly depend on the situation, so one choice serves for all
                    cands = []
                    for v in o[x]:
                        c = best.copy(); c[g, :, x] = v
                        if (c != best).any(): cands.append(c)
                    changed |= attempt(cands)
            if not changed: break
        return best

    def solve(self, adaptive=True, rounds=10, quick=600, careful=2500, final=10000, start=None, verbose=False):
        """Grow each side's list of plans with answers to the other's best mix until nothing new helps.

        `start` gives plans from a similar battle to begin from, which saves time.
        Returns win rates, each side's plans with how often to use them, and what switching could still gain."""
        pools = [[self.start_plan()] + [self.allowed(p) for p in (start[k] if start else [])] + self.hit_and_run(k) + self.close_in(k) for k in (0, 1)]
        pay = {}                                  # (i, j) -> each side's score, plan i against plan j
        gain = [1.0, 1.0]
        for step in range(rounds):
            mix = self.balance(pools, pay, careful)
            pairs = [[pools[k][int(np.argmax(mix[k]))] for k in (0, 1)]] + ([[pools[0][0], pools[1][0]]] if step == 0 else [])
            if any(self.runs_long(a, b) for a, b in pairs):
                self.search_G[E.G_MAX] = self.G[E.G_MAX]; pay.clear(); mix = self.balance(pools, pay, careful)
            ad = adaptive and (step >= 2 or start is not None)
            fresh = []
            for k in (0, 1):
                seed = self.seed * 1_000_003 + step * 20_011 + k * 5_003
                foes = self.sample(pools[1 - k], mix[1 - k])
                best = pools[k][int(np.argmax(mix[k]))]
                if ad or not adaptive:            # start from the enemy's plan if it would do better in this side's hands
                    ideas = [best] + [self.borrow(k, pools[1 - k][j]) for j in np.argsort(mix[1 - k])[::-1][:3] if mix[1 - k][j] > 0]
                    best = ideas[int(np.argmax([self.score(k, p, foes, careful, seed + 3) for p in ideas]))]
                new = self.improve(k, best, foes, ad, quick, careful, seed)
                now = sum(w * self.score(k, p, foes, 8000, seed + 1) for p, w in zip(pools[k], mix[k]) if w > 0)
                gain[k] = max(0.0, self.score(k, new, foes, 8000, seed + 1) - now)
                if gain[k] > 0.005: fresh.append((k, new))
            for k, p in fresh: pools[k].append(p)
            if verbose: print("  step", step, "gain", [round(g, 3) for g in gain], [np.round(m, 2).tolist() for m in mix])
            if max(gain) < 0.015 and (ad or not adaptive): break
        mix = self.balance(pools, pay, careful)
        stack = np.stack([self.merge(a, b) for a in self.sample(pools[0], mix[0]) for b in self.sample(pools[1], mix[1])])
        wins, length, out = E.simulate(final, self.seed, self.S, self.W, stack, self.G)
        plans = [sorted(((float(w), p) for w, p in zip(mix[k], pools[k]) if w >= 0.05), key=lambda x: -x[0]) for k in (0, 1)]
        return dict(wins=wins, length=length, rounds=float((length * np.arange(len(length))).sum()) / final, out=out, n=final,
                    main=[p[0][1] for p in plans], plans=plans, gain=gain, stack=stack)

    @staticmethod
    def sample(pool, mix, slots=10):
        """Plans repeated in proportion to how often they are used."""
        share = np.asarray(mix) * slots; n = np.floor(share).astype(int)
        for i in np.argsort(n - share)[:slots - n.sum()]: n[i] += 1
        return [p for p, c in zip(pool, n) for _ in range(c)]

    def balance(self, pools, pay, n):
        """How often each side should use each of its plans so that the other cannot exploit it."""
        A = np.zeros((len(pools[0]), len(pools[1]))); B = A.copy()
        for i, p in enumerate(pools[0]):
            for j, q in enumerate(pools[1]):
                if (i, j) not in pay: pay[i, j] = (self.score(0, p, [q], n, 17), self.score(1, q, [p], n, 17))
                A[i, j], B[i, j] = pay[i, j]
        a = np.zeros(len(A)); b = np.zeros(A.shape[1]); a[0] = b[0] = 1
        for t in range(6000):                     # each side keeps answering the other's record so far
            if t == 1000: a *= 0.001; b *= 0.001   # forget the opening moves
            i = int(np.argmax(A @ b)); j = int(np.argmax(a @ B)); a[i] += 1; b[j] += 1
        return a / a.sum(), b / b.sum()


POSTURE = ("offense", "defense", "balanced")
ENGINEER = ("nothing", "boost", "hard burn", "flywheel to level 1", "shields", "weapons", "flywheel to level 2")
CAPTAIN = ("pilot", "engineer", "first shot", "sensors")
SIT = ("Even", "Enemy disrupted", "Disrupted")


JOBS = ((E.J_SUITE, "sensor suite"), (E.J_ECM, "ECM"), (E.J_JAM, "jammer"), (E.J_DECOY, "decoys"), (E.J_PURGE, "virus removal"), (E.J_RADAR, "defense radar"), (E.J_DARK, "Deep Stealth"))


def orders(row, captain=False, sensors=False):
    t = f"range {row[E.P_RANGE]}, {POSTURE[row[E.P_POST]]}"
    if row[E.P_RESERVE]: t += f", keep {row[E.P_RESERVE]} SP"
    if row[E.P_GUN]: t += ", aim"
    t += f", {ENGINEER[row[E.P_ENG]]}"
    if row[E.P_ENG] == E.E_BURN: t += f" when {E.BURN_AT[row[E.P_BURN]]} or more ticks off that range"
    if row[E.P_MIN] > -10: t += f", slow weapons at {row[E.P_MIN]:+d} or better"
    if row[E.P_RUN] < E.NEVER: t += f", run once {row[E.P_RUN]}% of DP is lost"
    if row[E.P_PD]: t += ", ignore missiles" if row[E.P_PD] > 10**6 else ", shoot down big missiles only"
    if row[E.P_FIX] > 1: t += ", never stop to repair" if row[E.P_FIX] == E.NEVER else f", repair at {row[E.P_FIX]}+ disruption"
    if captain: t += f", captain helps the {CAPTAIN[row[E.P_CAPT]]}"
    if row[E.P_LAUNCH]: t += ("", ", hold missiles", ", launch missiles within 1 tick", ", launch rockets first")[row[E.P_LAUNCH]]
    if row[E.P_FLARE]: t += ", save flares" if row[E.P_FLARE] > 10**6 else ", flares at big missiles only"
    if row[E.P_SOLO]: t += ", save REA to dodge"
    if row[E.P_FREE]: t += ("", ", repair before breaking free", ", never stop to break free")[row[E.P_FREE]]
    if row[E.P_TOUCH]: t += ("", ", ram at 0 km", ", board at 0 km", ", board at 0 km and keep tightening the grapple")[row[E.P_TOUCH]]
    if row[E.P_PART]: t += ", aim at the exposed component"
    if row[E.P_GAMBLE] != E.LAST_RESORT: t += (", never gamble on System Failure", "", ", gamble on System Failure from 8 disruption")[row[E.P_GAMBLE]]
    if row[E.P_REBOOT]: t += ("", ", repair before restarting systems", ", never restart systems")[row[E.P_REBOOT]]
    if row[E.P_SPREAD] > -99: t += ", spread fire" + (f" at {row[E.P_SPREAD]:+d} or worse" if row[E.P_SPREAD] < 99 else "")
    if row[E.P_STYLE]: t += ("", ", fire one round and hide the next", ", hold fire to stay hidden")[row[E.P_STYLE]]
    if row[E.P_GIVE]: t += ", share sensors with a friend"
    if sensors or row[E.P_SENSE] & (E.J_PURGE | E.J_DARK | E.J_RADAR): t += ", sensor operator runs " + (" and ".join(n for j, n in JOBS if row[E.P_SENSE] & j) or "nothing")
    return t


FITTED = [E.SUITE, E.ECM, E.JAMMER, E.DECOYS, E.RADAR, E.DARK]      # what the sensor operator can be busy with


def describe(S, plan, group, sits):
    """The plan in words; one line when it never changes."""
    ship = S[S[:, E.GROUP] == group][0]; choice = np.count_nonzero(ship[FITTED]) > 1 or ship[E.SOLO] and ship[FITTED].any()
    rows = [(s, orders(plan[group, s], ship[E.CAPT_LV] > 0, choice)) for s in sits]
    if len({t for _, t in rows}) == 1: return rows[0][1]
    name = lambda s: SIT[s % 3] + (" + recharging" if s // 3 % 2 else "") + (" + enemy recharging" if s >= 6 else "")
    return "; ".join(f"{name(s)}: {t}" for s, t in rows)


def advice(S, plans, group, sits):
    """All the plans a captain mixes, with how often to use each."""
    seen = {}
    for w, p in plans:
        t = describe(S, p, group, sits); seen[t] = seen.get(t, 0) + w
    if len(seen) == 1: return next(iter(seen))
    total = sum(seen.values())
    return " OR ".join(f"[{w / total:.0%}] {t}" for t, w in sorted(seen.items(), key=lambda x: -x[1]))
