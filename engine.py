"""JAGS space combat engine.

Plays whole fights under the rules in "JAGS Space: Space Combat". Everything here
works on plain integer arrays so numba can compile it; sheets.py builds the arrays.

Skill bonuses use the "+4" form: a roll succeeds when 4d6-4 + bonus >= 10.
"""
import numpy as np

try:
    from numba import njit, prange
except ImportError:  # still correct without numba, but hundreds of times slower
    prange = range

    def njit(*a, **k):
        return a[0] if a and callable(a[0]) else (lambda f: f)

VERSION = "1.19"

# ---- ship columns ---------------------------------------------------------
SHIP = ("side", "group", "dp", "bp", "field", "dr", "pen", "move", "off", "def",
        "pilot", "pilot_lv", "pilot_rea", "eng", "eng_lv",
        "sens", "sens_lv", "missiles", "rockets", "recharge", "suite", "flywheel",
        "capacitor", "nitro", "ecm", "goal", "asst", "asst_lv", "capt", "capt_lv", "solo", "flares",
        "sens_rea", "jammer", "stealth", "decoys", "firewall", "slick", "shielding", "parasites",
        "cargo", "decks", "grapple", "penetrator", "marines", "security", "station", "leash", "expose", "exp_dp", "exp_dr", "exp_pen",
        "thrust", "screen", "extra_fuel", "evade", "dark", "shell", "link", "radar", "fighter", "leak", "old", "brittle", "soft", "strain", "tinder", "boom", "worn", "loose", "bare")
(SIDE, GROUP, DP, BP, FIELD, DR, PEN, MOVE, OFF, DEF, PILOT, PILOT_LV, PILOT_REA, ENG, ENG_LV,
 SENS, SENS_LV, MISSILES, ROCKETS, RECHARGE, SUITE, FLYWHEEL,
 CAPACITOR, NITRO, ECM, GOAL, ASST, ASST_LV, CAPT, CAPT_LV, SOLO, FLARES,
 SENS_REA, JAMMER, STEALTH, DECOYS, FIREWALL, SLICK, SHIELDING, PARASITES,
 CARGO, DECKS, GRAPPLE, PENETRATOR, MARINES, SECURITY, STATION, LEASH, EXPOSE, EXP_DP, EXP_DR, EXP_PEN,
 THRUST, SCREEN, EXTRA_FUEL, EVADE, DARK, SHELL, LINK, RADAR, FIGHTER, LEAK, OLD, BRITTLE, SOFT, STRAIN, TINDER, BOOM, WORN, LOOSE, BARE) = range(len(SHIP))
# evade to fighter belong to the trial rules (trial.py) and are 0 on every ship in the spreadsheet: a fighter pilot's Evasion pool, Deep Stealth,
# a polymer shell (its Buffer Points are in bp), a data link, a defense radar, and 1 for a fighter.
# leak to worn are the trial rules' defects: points of range penalty that enemies a tick or more away ignore (double with a working Sensor Suite);
# what old computers take off the sensor operator's skill, already taken off sens (enemy ECM, stealth and jammers also count double); extra disruption;
# what comes off structure rolls; what boosting the engines does to the guns, 1 for -2 to hit and 2 for no fire at all; the fire a bad hit may start, as a
# percentage of DP; the damage a knocked-out ship does to its tick when it explodes, also as a percentage of DP; 1 if Damage Control does half as much;
# what the pilot loses besides while the ship is disrupted; and the Intensity of the radiation a bare reactor gives off in round BARE_ROUND (its extra thrust is in thrust).
# cargo is tons carried; decks is 1 for a crew big enough to be spread over several; grapple is points above the usual 12;
# station is 0 for a ship, 1 for a small or medium station and 2 for a large one, which may move leash ticks from its start;
# expose is the part of the ship that can be aimed at (see PARTS), with its own DP and armor;
# thrust is maneuver SP the engines give every round; screen is how many incoming missiles a missile screen shoots at in a round, without a gunner;
# extra_fuel is burns of fuel carried on top of the usual 10
CRIPPLE, ESCAPE, BOARD, CRIPPLE_OR_RUN = 0, 1, 2, 3

# ---- weapon mount columns (one row per gun, each with its own gunner) -------------
MOUNT = ("ship", "damage", "pen", "rof", "km", "bonus", "cooldown", "battery", "launcher", "energy",
         "init", "rea", "gun", "gun_lv", "ammo", "effect", "intensity", "reach",
         "pd", "strip", "salvo", "speed", "mpen", "heavy", "spread", "bloom", "burn", "fall", "depth", "seize", "stall", "glow")
# ammo is how many times a gun can fire in one battle; 0 means no limit. reach is the longest shot in km; 0 means no limit.
# damage of a launcher is the size of its missiles, as a percentage of a Pinnace's, and its intensity that of its parasites, 0 for the usual one
# launcher is 1 for a tube that fires anything, TUBE_SLOW for one that fires siege missiles and parasites, and TUBE_FAST for one that fires rockets
# pd is the bonus of a point defense turret against missiles. It shoots at nothing else, and spends 3 REA a shot instead of 5.
# strip is how much more a hit takes off the power field, as a percentage of what the field absorbed.
# spread to depth belong to the trial rules: the damage % of spread fire, 1 for a plasma bloom, the base damage of the burn a warhead starts,
# the ticks after which a burst cannon loses 4 a tick, and 1 for a tube of depth charges. seize to glow are defects: a roll to hit under this number
# shuts the gun down, for the next round and as many more as stall says; and what its glow adds to a dodge.
# A launcher with a salvo carries its own missiles and fires that many at once. Its damage is then the damage of each, its ammo and
# cooldown count launches, and speed (ticks a round), mpen (what makes them harder to shoot down) and heavy (1 for a torpedo) are its missiles'.
W_SHIP, W_DMG, W_PEN, W_ROF, W_KM, W_BONUS, W_COOL, W_BAT, W_LAUNCH, W_ENERGY, W_INIT, W_REA, W_GUN, W_GUN_LV, W_AMMO, W_EFFECT, W_INT, W_REACH, W_PD, W_STRIP, W_SALVO, W_SPEED, W_MPEN, W_HEAVY, W_SPREAD, W_BLOOM, W_BURN, W_FALL, W_DEPTH, W_SEIZE, W_STALL, W_GLOW = range(len(MOUNT))
TUBE_SLOW, TUBE_FAST = 2, 3

# What a weapon does when it hits. 0 is damage. The others are resisted attacks: the target rolls against the weapon's
# Intensity, and the worse it fails, the worse the effect. A new kind of weapon gets its own number here and a branch in `afflict`.
EFFECTS = ("damage", "targeting virus", "systems virus", "tractor beam", "harpoon", "weapon EMP", "sensor EMP", "heavy EMP")
(R_NONE, R_TARGETING, R_SYSTEMS, R_TRACTOR, R_HARPOON, R_GUNS, R_BLIND, R_HEAVY) = range(len(EFFECTS))

# ---- plan columns: what a captain does in one situation ----------------------
PLAN = ("range", "posture", "reserve", "gunnery", "engineer", "min_mod", "run_at", "intercept", "repair_at",
        "captain", "launch", "flare", "solo", "sensors", "free", "contact", "gamble", "reboot", "part", "burn_at", "spread", "style", "give")
P_RANGE, P_POST, P_RESERVE, P_GUN, P_ENG, P_MIN, P_RUN, P_PD, P_FIX, P_CAPT, P_LAUNCH, P_FLARE, P_SOLO, P_SENSE, P_FREE, P_TOUCH, P_GAMBLE, P_REBOOT, P_PART, P_BURN, P_SPREAD, P_STYLE, P_GIVE = range(len(PLAN))
OFFENSE, DEFENSE, BALANCED = 0, 1, 2
NEVER = 9999                                  # run_at is the percent of DP lost at which a ship breaks off
                                              # intercept is the smallest missile damage worth shooting down,
                                              # repair_at the disruption at which the engineer stops to fix it
                                              # flare is the smallest missile damage worth a flare
TO_PILOT, TO_ENGINEER, TO_GUNNER, TO_SENSORS = range(4)       # whose roll the captain's Tactics helps
LAUNCH, HOLD, CLOSE, ROCKETS_FIRST = range(4)                 # when to use a missile tube
FIRE_FIRST, DODGE_FIRST = 0, 1                                # how a one-person crew spends REA
VOLLEY, AIM = 0, 1
J_SUITE, J_ECM, J_JAM, J_DECOY, J_PURGE, J_RADAR, J_DARK = 1, 2, 4, 8, 16, 32, 64      # jobs for the sensor operator, added together. Each costs 5 REA
FREE_FIRST, REPAIR_FIRST, NEVER_FREE = range(3)               # when the engineer breaks the ship free of what a resisted attack did
KEEP_CLEAR, RAM, GRAPPLE_ON, GRAPPLE_TIGHT = range(4)         # what to do to an enemy at 0 km; the last also spends REA to tighten its grapple
NO_GAMBLE, LAST_RESORT, GAMBLE_EARLY = range(3)               # when to take a System Failure roll in place of disruption: never, at 16 or more, at 8 or more
REBOOT_FIRST, MEND_FIRST, NO_REBOOT = range(3)                # whether the engineer restarts a failed system before or after repairing disruption
AT_HULL, AT_PART = 0, 1                                       # what gunners aim at on an enemy with an exposed component
BURN_AT = np.array([4, 2, 8, 14, 20])                          # what burn_at stands for: a captain ordering Hard Burns wants one when the range is at least this many ticks from the one to hold
E_NONE, E_BOOST, E_BURN, E_FLY, E_SHIELD, E_WEAPON, E_FLY2 = range(7)     # the two flywheel orders charge it to level 1 or 2, then boost

# A situation is: condition (0 even, 1 enemy disrupted, 2 I am disrupted)
#   + 3 if my slow weapons are recharging + 6 if the enemy's are.
SITUATIONS = 12

# ---- game settings ------------------------------------------------------------
SETTINGS = ("start", "max_rounds", "structure", "boarding_skill", "missile_range", "missile_speed",
            "missile_penalty", "missile_mod", "missile_fuel", "missile_dmg", "rocket_dmg",
            "start_charged", "missile_offense", "missile_blast", "rocket_blast",
            "missile_targeting", "flare_bonus", "soft_kill", "jam_step", "stealth_lock", "stealth_mod", "decoy_odds",
            "protection", "parasite_intensity", "grip_cost", "burn_rounds", "escape_ticks", "past_limit", "suite_rea",
            "gambling", "fight_on", "called", "blow_up", "break_free", "nitro_pull", "burn_pull",
            "line_from", "line_every", "line_min", "track_from", "track_every", "track_max", "closing", "screen_bonus", "give_up",
            "fuel", "burn_limit", "desperate_at", "run_dry", "burn_to_attack", "flank", "cold", "green", "stun", "rocket_speed", "rocket_penalty")
(G_START, G_MAX, G_STRUCT, G_TEAM, G_MRANGE, G_MSPEED, G_MPEN, G_MMOD, G_MFUEL, G_MDMG,
 G_RDMG, G_CHARGED, G_MOFF, G_MBLAST, G_RBLAST, G_MTARGET, G_FLARE,
 G_SOFT, G_JAM, G_LOCK, G_HIDE, G_DECOY, G_PROTECT, G_PARASITE, G_GRIP, G_BURN, G_CLEAR, G_PAST, G_SUITE,
 G_GAMBLE, G_FIGHT_ON, G_CALLED, G_BLOW_UP, G_BREAK, G_NITRO_PULL, G_BURN_PULL,
 G_LINE, G_LINE_EVERY, G_LINE_MIN, G_TRACK, G_TRACK_EVERY, G_TRACK_MAX, G_CLOSING, G_SCREEN, G_GIVE_UP,
 G_FUEL, G_BURN_LIMIT, G_DESPERATE, G_DRY, G_ATTACK, G_FLANK, G_COLD, G_GREEN, G_STUN, G_RSPEED, G_RPEN) = range(len(SETTINGS))
DEFAULT_SETTINGS = np.array([10, 100, 2, 4, 4, 1, 0, 4, 10, 5000, 500, 0, 12, 500, 50, 4, 8, -4, 2, 4, -3, 3, 50, 4000, 2, 1, 11, 5, 8,
                             1, 0, -6, 0, 1, 2, 4,
                             0, 1, 1, 0, 1, 12, 0, 0, 0,
                             10, 3, 33, 1, 0, 0, 0, 0, 0, 1, 0], np.int64)
# flank to stun are the trial rules' surprise, and side 1 is the surprised one: whether side 0 comes from both sides, for how many rounds
# side 1's guns and power field are down, for how many it can neither boost nor dodge, and for how many it cannot maneuver at all.
# gambling lets captains take System Failure rolls. fight_on keeps a ship going after 16 or more disruption from one hit, with a
# chance that 8 of it cannot be repaired. It is then out once its disruption reaches this number in all. blow_up makes firing captains
# destroy a ship at 0 or less on the System Failure table, where they otherwise wreck its engines. boarding_skill is the bonus of the boarders who work on security and the computer.
# decoy_odds: a shot that would hit, or a missile, takes the decoy instead on a 1d6 roll of this or less
# break_free lets a grappled ship try to pull loose, and nitro_pull and burn_pull are what nitro and a Hard Burn add to that
# Converging courses, off at 0: from round line_from the Position Line loses an end space every line_every rounds, from alternate ends, until it is
# line_min ticks long, and ships on a lost space move in with it. It has no ends while anyone is trying to get away, or in a fight with a station.
# give_up is the smallest fleet that gives up, and so loses, at the end of a round with over half its ships out. 0 means nobody does
# fuel is the burns a ship carries. One has gone on getting up to speed, so a fight can use one less, and a ship that uses them all cannot slow down.
# burn_limit is the Hard Burns a captain makes freely, plus one for each burn of extra fuel. Only a desperate captain makes more: one whose ship is disrupted,
# held by a grapple, or has lost desperate_at percent of its DP. With run_dry, a ship that has no fuel left for the burn due every 10 rounds is out of the fight.
# burn_to_attack lets captains make Hard Burns whenever they help. At 0 they only make them to get away, to chase an enemy who is getting away, or to pull loose from a grapple
# From round track_from every shot at a ship gets +1, and +1 more every track_every rounds, up to track_max. closing is that bonus now; `fight` sets it

# Damage multipliers by (roll + modifier), JAGS core p. 59.
IMP = np.array([0, .1, .25, .25, 1/3, 1/3, .5, .5, .7, .7, .8, .8, .9, 1, 1, 1.1, 1.2, 1.2,
                1.3, 1.3, 1.3, 1.5, 1.5, 1.5, 1.5, 1.5, 1.75, 1.75, 1.75, 1.75, 2.0])
PENT = np.array([0, .1, .25, .25, 1/3, 1/3, .5, .7, .7, .8, .8, .9, 1, 1, 1.1, 1.2, 1.2, 1.3, 1.3,
                 2, 2, 2, 2, 2, 2, 2, 2.5, 2.5, 2.5, 2.5, 2.5, 3, 3, 3, 3, 3, 4, 4, 4, 4, 8.0])

# per-ship totals returned by simulate()
OUT = ("survived", "escaped", "shots", "hits", "dealt", "taken", "range_sum", "range_n",
       "disrupt_round", "disrupt_n", "launched", "missile_hits", "boarding_range", "ran", "fuel", "flares", "nitro", "rockets", "decoys", "soft_kills", "affected",
       "gambles", "destroyed", "fires", "rams", "docked", "parts", "burns", "pushed", "dry", "dark", "charges", "wrecked")
O_SURV, O_ESC, O_SHOT, O_HIT, O_DEALT, O_TAKEN, O_RSUM, O_RN, O_DR, O_DN, O_LAUNCH, O_MHIT, O_NEAR, O_RAN, O_FUEL, O_FLARE, O_NITRO, O_ROCKET, O_DECOY, O_SOFT, O_AFFECT, O_GAMBLE, O_BLOWN, O_FIRE, O_RAM, O_DOCK, O_PART, O_BURN, O_PUSH, O_DRY, O_DARK, O_CHARGE, O_WRECK = range(len(OUT))      # burns is Hard Burns; pushed and dry count the fights with more of them than burn_limit, and with no fuel left

# how fights ended, as counted by simulate(). The first four add up to every fight, and the rest say more about them.
ENDS = ("no result", "side 0 wins", "side 1 wins", "broke off", "won by escaping", "won by boarding",
        "parted by agreement", "both knocked out", "won by the enemy giving up")
BY_ESCAPE, BY_BOARDING, BY_AGREEMENT, BY_GIVING_UP = 4, 5, 6, 8

# ---- the log ------------------------------------------------------------------
# Each log row is: round, event code, then the event's own columns, named here in order.
# story.py turns the rows into words. Dice columns hold the bare 4d6-4 roll; -1 means no roll was made.
EVENTS = {
    "state": "ship pos dp_lost bp field dis state far missiles rockets nitro fly burn running decoys decoy virus grip blind jinxed weak fire engine hull lasting dock fuel",
    "escape": "ship unseen",
    "situation": "ship target situation distance",
    "run": "ship dp_lost",
    "engineer": "ship order repairing dice bonus margin fixed dis gained fly field charge burn before eased lent assist fuel burns",
    "pilot": "ship dice bonus dis eased margin pilot_sp move_sp dodges burning lent loose",
    "sensors": "ship dice bonus dis eased margin lent jam jobs decoys",
    "nitro": "ship left",
    "initiative": "ship gun dice bonus",
    "missile": "slot target distance fuel result shooter offense defense",
    "bid": "ship total want distance reserve target",
    "tick": "ship start end cost from_move pilot_sp move_sp target turn",
    "allocate": "ship sp offense defense nearest posture far lost",
    "dogfight": "ship target dice offense defense target_offense target_defense range",
    "hold": "ship gun target reason value need",
    "shot": "ship target gun km skill bonus offense defense range_mod suite dis eased ecm aim dice margin lent hide jinx blur charge called closing radar spread leak strain",
    "dodge": "ship shooter dice bonus dis eased margin needed worked left glow",
    "damage": "ship target gun base charge pen pen_def save_dice save_mod margin used dice chart total",
    "hit": "ship damage field_took armor_took bp_took dp_took dp_lost size condition row dice margin disruption dis state bp field gambled inside",
    "lock": "ship target gun distance skill range_mod dis jinx blur ecm eased aim dice margin",
    "launch": "ship target gun damage slot distance left parasite",
    "intercept": "ship slot gun km skill offense range_mod dis eased penalty dice margin jinx radar strain",
    "leave": "distance",
    "fuel": "ship left out",
    "captain": "ship dice bonus margin helps lent",
    "assistant": "ship dice bonus eased margin order repaired dis",
    "overrun": "ship target dice range",
    "flare": "ship slot dice bonus dis eased margin need left jam",
    "softkill": "ship slot dice bonus dis eased margin need jam",
    "decoyed": "ship shooter gun gone die",
    "resist": "ship target gun effect intensity value dice mod skill margin level struck dis state",
    "held": "ship by gun level lost",
    "release": "ship gun",
    "free": "ship what gun dice bonus dis eased lent margin level left",
    "purge": "ship margin left",
    "failure": "ship dice mod number system gun detail left hazard_dice hazard hazard_mod amount state",
    "wounded": "ship post gun dice need margin loss intensity",
    "burning": "ship fire dice total",
    "fix": "ship what gun dice bonus lent margin left",
    "lasting": "ship dice bonus eased mod margin stuck",
    "ram": "ship target dice bonus dis eased offense defense margin base dice2 total",
    "dock": "ship target dice bonus dis eased offense defense rating margin grapple target_grapple grapple_bonus target_bonus held",
    "breach": "ship target gun dice total armor open",
    "boarders": "ship target dice bonus target_dice target_bonus margin result lost",
    "seize": "ship target dice dice2 bonus need security computer state",
    "undock": "ship target",
    "clamp": "ship target tighten dice bonus target_dice target_bonus margin before level burn nitro again",
    "part_hit": "ship shooter gun damage field_took armor_took took lost dice mod margin out field",
    "converge": "low high bonus moved",
    "screen": "ship slot dice bonus penalty margin left",
    "stripped": "ship by gun lost left",
    "gaveup": "side left of",
    "dark": "ship margin",
    "shown": "ship why",
    "raised": "ship field",
    "shed": "ship",
    "lostlock": "slot ship",
    "bloom": "ship gun target distance",
    "swept": "slot die",
    "charge": "ship gun target distance round",
    "evade": "ship by margin after left",
    "ignite": "ship by fire",
    "link": "ship friend what",
    "seized": "ship gun dice need rounds",
    "tinder": "ship dice fire",
    "explode": "ship target dice base total phase",
    "exposed": "ship intensity",
}
(EV_STATE, EV_ESCAPE, EV_SITUATION, EV_RUN, EV_ENGINEER, EV_PILOT, EV_SENSORS, EV_NITRO, EV_INIT, EV_MISSILE,
 EV_BID, EV_TICK, EV_ALLOCATE, EV_DOGFIGHT, EV_HOLD, EV_SHOT, EV_DODGE, EV_DAMAGE, EV_HIT, EV_LOCK, EV_LAUNCH,
 EV_INTERCEPT, EV_LEAVE, EV_FUEL, EV_CAPTAIN, EV_ASSISTANT, EV_OVERRUN, EV_FLARE, EV_SOFTKILL, EV_DECOYED,
 EV_RESIST, EV_HELD, EV_RELEASE, EV_FREE, EV_PURGE,
 EV_FAILURE, EV_WOUNDED, EV_BURNING, EV_FIX, EV_LASTING, EV_RAM, EV_DOCK, EV_BREACH, EV_BOARDERS, EV_SEIZE, EV_UNDOCK, EV_CLAMP, EV_PART_HIT, EV_CONVERGE, EV_SCREEN, EV_STRIPPED, EV_GAVEUP,
 EV_DARK, EV_SHOWN, EV_RAISED, EV_SHED, EV_LOSTLOCK, EV_BLOOM, EV_SWEPT, EV_CHARGE, EV_EVADE, EV_IGNITE, EV_LINK, EV_SEIZED, EV_TINDER, EV_EXPLODE, EV_EXPOSED) = range(len(EVENTS))
LOG_WIDTH = 2 + max(len(v.split()) for v in EVENTS.values())
BY_FIRING, BY_CONTACT, BY_CHARGE = range(3)       # what gave away a ship that had gone dark
M_CLOSER, M_ARRIVED, M_EVADED, M_HIT, M_SPENT, M_BLAST, M_FOOLED = range(7)     # what happened to a missile
H_RECHARGE, H_RANGE, H_AMMO, H_TARGET, H_POOR, H_REA, H_PASSED, H_SAVE, H_LOCK, H_REACH, H_DOWN, H_HELD, H_HIDE, H_CROWD, H_POWER = range(15)      # why a gun held fire
# Electronic warfare this round, one row per ship: its Sensor Ops margin; the same for its sensor suite and ECM, or -99 if
# they are off; what stealth takes off shots at it; its decoy, as the launch margin + 1, 0 if none is out; the penalty from
# enemy jammers; how strongly it jams; and the REA its operator has left.
X = ("sens", "suite", "ecm", "hide", "decoy", "jammed", "jams", "left", "dark", "radar", "level")
X_SENS, X_SUITE, X_ECM, X_HIDE, X_DECOY, X_JAMMED, X_JAMS, X_LEFT, X_DARK, X_RADAR, X_LEVEL = range(len(X))

# What resisted attacks have done, one row per ship: the systems virus penalty; how hard it is held, 0 to 4, and the gun that
# holds it + 1; and how badly its sensors are hurt, 0 to 4. Then one row per gun: whether a targeting virus stays on it, how many
# rounds a passing one has left, and how badly an EMP has hurt it, 0 to 4.
F_VIRUS, F_GRIP, F_BY, F_BLIND = range(4)
M_JINX, M_BRIEF, M_WEAK, M_DOWN, M_HURT = range(5)          # then whether System Failure has it out of action, 2 for good; and its gunner's wound penalty

# What System Failure, fire and boarding have done, one row per ship: the captain's orders on gambling; Damage Control points left
# to restart the engine, sensors and guns (GONE if they cannot be), 0 if they work; how often the engine and the hull have failed; whether crew and cargo
# have been hit; the to-hit penalty from failed computers; the size of the fire and who lit it; disruption that cannot be repaired; the ship it has grappled
# + 1; the ship that has grappled it + 1; whether its boarders are through the hull, hold the bridge, and have beaten the security system and the computer;
# whether it still has boarders; whether it blew up; damage to its exposed component, and whether that is out; how firmly it is
# holding the ship it has grappled, 1 to 4; and wounds of five of the crew
HARM = ("gamble", "engine", "sensors", "guns", "engine_hits", "hull_hits", "crew_hit", "cargo_hit", "blur", "fire", "fire_by", "lasting", "dock", "held",
        "breach", "bridge", "security", "computer", "party", "blown", "part_lost", "part_out", "clamp", "pilot", "engineer", "operator", "captain", "assistant")
(A_GAMBLE, A_ENGINE, A_SENSORS, A_GUNS, A_ENGINE_HITS, A_HULL, A_CREW, A_CARGO, A_BLUR, A_FIRE, A_LIT, A_LASTING, A_DOCK, A_HELD,
 A_BREACH, A_BRIDGE, A_SECURITY, A_COMPUTER, A_PARTY, A_BLOWN, A_PART, A_PART_OUT, A_CLAMP, A_WOUND) = range(24)
GONE = 10**9
BARE_ROUND = 4                                                # when a bare reactor irradiates its crew, once a fight
POSTS = (PILOT, ENG, SENS, CAPT, ASST)                        # the crew who can be wounded, besides the gunners
# What a System Failure roll takes out, in the order of the book's table. PARTS are the ones that can be an exposed component
(Y_BLOWN, Y_ENGINE, Y_CREW, Y_HULL, Y_LIFE, Y_GUNS, Y_SENSORS, Y_CARGO) = range(8)
PARTS = {"none": 0, "engine": Y_ENGINE, "weapons": Y_GUNS, "sensors": Y_SENSORS}


def new_log(rows=0):
    """Room for `rows` events. The last row is scratch space, so a log of 0 rows records nothing."""
    return np.zeros((rows + 1, LOG_WIDTH), np.int64)


# every equally likely result of four 0-5 dice, so a roll is a single draw
DICE = np.array([a + b + c + d for a in range(6) for b in range(6) for c in range(6) for d in range(6)])


@njit(cache=True)
def roll():
    return DICE[int(np.random.random() * 1296)]


@njit(cache=True)
def eased(penalty, level):
    """Level 1 doubles penalties, level 3 ignores 3 points of them, level 4 ignores 6. penalty <= 0."""
    if level <= 1:
        return 2 * penalty
    if level >= 4:
        return min(0, penalty + 6)
    if level == 3:
        return min(0, penalty + 3)
    return penalty


@njit(cache=True)
def save_mod(defense, damage):
    """Armor save modifier: a resisted contest, scaled by the lower value."""
    low = min(defense, damage)
    if low <= 20: d = 1
    elif low <= 100: d = 5
    elif low <= 200: d = 10
    elif low <= 500: d = 25
    elif low <= 1000: d = 50
    elif low <= 1500: d = 75
    elif low <= 5000: d = 100
    else: d = 1000
    return defense // d - damage // d


@njit(cache=True)
def damage_done(base, is_pen, pen_def, margin, tr):
    """Damage before power field and armor. Saved PEN hits use the Impact chart.
    `tr` keeps the working for the log: damage dice, save dice, save modifier, margin used, chart (0 IMP, 1 PEN)."""
    r = roll()
    tr[0] = r; tr[1] = -1; tr[2] = 0; tr[4] = 0
    if is_pen:
        tr[1] = roll(); tr[2] = save_mod(pen_def, base)
        if tr[1] + tr[2] < 10:
            if margin >= 6:
                margin *= 2
            tr[3] = margin; tr[4] = 1
            return int(round(base * PENT[max(0, min(40, r + margin))]))
    tr[3] = margin
    return int(round(base * IMP[max(0, min(30, r + margin))]))


@njit(cache=True)
def wound_disruption(hit, dp, taken, structure, tr):
    """Disruption caused by a hit of `hit` DP on a ship that has already lost `taken`.
    `tr` keeps the size of the hit, the ship's condition, the table row used, the dice and the margin."""
    size = 0 if 3 * hit < dp else 1 if hit < dp else 2 if hit < 2 * dp else 3
    cond = 0 if 3 * taken < dp else 1 if taken < dp else 2 if taken < 2 * dp else 3
    # row of the effects table: 0 none, 1 light, 2 major, 3 critical
    if cond == 0: row = size
    elif cond == 1: row = max(1, size)
    elif cond == 2: row = 1 if size == 0 else 2 if size < 3 else 3
    else: row = 2 if size == 0 else 3
    tr[0] = size; tr[1] = cond; tr[2] = row; tr[3] = -1; tr[4] = 0
    if row == 0:
        return 0
    tr[3] = roll()
    m = tr[3] + structure - (2 if cond >= 2 else 0) - 10      # a badly damaged ship rolls at -2
    tr[4] = m
    if row == 1:
        return 0 if m >= 3 else 4 if m >= 0 else 8 if m >= -3 else 16 if m >= -5 else 20
    if row == 2:
        return 0 if m >= 8 else 4 if m >= 5 else 8 if m >= 3 else 16 if m >= -1 else 20 if m >= -3 else 28 if m >= -5 else 56
    return 0 if m >= 10 else 4 if m >= 7 else 8 if m >= 5 else 16 if m >= 0 else 20 if m >= -3 else 28 if m >= -5 else 56


@njit(cache=True)
def rank_into(order, key):
    """Fill `order` with the positions of `key` from lowest to highest."""
    for i in range(len(key)):
        j = i
        while j > 0 and key[order[j - 1]] > key[i]:
            order[j] = order[j - 1]; j -= 1
        order[j] = i


@njit(cache=True)
def note(log, n, r, ev):
    """The next free log row, or the scratch row when the log is full or switched off."""
    k = n[0]
    if k < log.shape[0] - 1:
        n[0] += 1
    else:
        k = log.shape[0] - 1
    L = log[k]
    L[0] = r; L[1] = ev
    return L


@njit(cache=True)
def note_states(log, ln, r, pos, dp_lost, bp, field, dis, state, far, ammo_m, ammo_r, nitro, fly, burn, run, decoys, ew, W, fx, mfx, hx, fuel):
    for i in range(len(pos)):
        L = note(log, ln, r, EV_STATE)
        L[2] = i; L[3] = pos[i]; L[4] = dp_lost[i]; L[5] = bp[i]; L[6] = field[i]; L[7] = dis[i]; L[8] = state[i]
        L[9] = far[i]; L[10] = ammo_m[i]; L[11] = ammo_r[i]; L[12] = nitro[i]; L[13] = fly[i]; L[14] = burn[i]; L[15] = run[i]
        L[16] = decoys[i]; L[17] = ew[i, X_DECOY] > 0
        L[18] = fx[i, F_VIRUS]; L[19] = fx[i, F_GRIP]; L[20] = fx[i, F_BLIND]; L[21] = L[22] = 0
        L[23] = hx[i, A_FIRE]; L[24] = hx[i, A_ENGINE] > 0; L[25] = hx[i, A_HULL]; L[26] = hx[i, A_LASTING]; L[27] = hx[i, A_DOCK] > 0 or hx[i, A_HELD] > 0; L[28] = fuel[i]
        for w in range(len(W)):
            if W[w, W_SHIP] == i: L[21] += mfx[w, M_JINX]; L[22] += mfx[w, M_WEAK]


@njit(cache=True)
def spend(sp, first, limit, first_pts):
    """Buy up to `first` more points of a maneuver at 1 SP each to the limit, then 2 SP each."""
    pts = first_pts
    while pts < first:
        cost = 1 if pts < limit else 2
        if sp < cost:
            break
        sp -= cost
        pts += 1
    return sp, pts


@njit(cache=True)
def used(w, rnd, W, ready_at, ammo):
    """A gun that needs time to recharge, or has only so many shots, has just fired."""
    if W[w, W_COOL]: ready_at[w] = rnd + 1 + W[w, W_COOL]
    if W[w, W_AMMO]:
        ammo[w] -= 1
        if ammo[w] <= 0: ready_at[w] = 10**9


@njit(cache=True)
def spend_rea(i, S, ew, dodges):
    """The sensor operator does one more 5 REA job. A pilot flying alone gives up a shot or a dodge for it."""
    if S[i, SOLO]: dodges[i] -= 1
    else: ew[i, X_LEFT] -= 5


@njit(cache=True)
def flywheel_level(stored):
    """Each level adds 2 to every boost."""
    return 0 if stored < 10 else 1 if stored < 25 else 2 if stored < 46 else 3 if stored < 66 else 4


@njit(cache=True)
def job_cost(job, G):
    """REA for one job at the sensors. The books give 8 for the Sensor Suite and for ECM, and 5 for a flare."""
    return G[G_SUITE] if job == J_SUITE or job == J_ECM or job == J_DARK else 5


@njit(cache=True)
def resist(t, effect, power, S, G, bp, tr):
    """The target's Resistance Roll (JAGS core p. 87): DP + Buffer Points against Intensity, with the gap divided by a tenth of the
    lower value. Lost DP does not count against it. Returns 0 for no effect, up to 4 for Catastrophic."""
    virus = effect <= R_SYSTEMS
    guard = S[t, FIREWALL] if virus else S[t, SLICK] if effect <= R_HARPOON else S[t, SHIELDING]
    value = S[t, DP] + bp[t] + (S[t, DP] * G[G_PROTECT] // 100 if guard else 0)
    tr[0] = value; tr[1] = roll()
    tr[2] = int((value - power) * 10 / max(1, min(value, power)))
    tr[3] = (S[t, SENS] if virus else G[G_STRUCT] - S[t, SOFT]) - 2      # the attack's Power of 12 is +2; a sensor operator fights off a virus
    m = tr[1] + tr[2] + tr[3] - 10
    tr[4] = m
    return 0 if m >= 0 or power <= 0 else min(4, 1 + (-m - 1) // 3)


@njit(cache=True)
def strongest(t, W, mfx, col, below):
    """The most damaging gun on a ship that is not yet this badly affected, or -1."""
    best = -1
    for w in range(len(W)):
        if W[w, W_SHIP] == t and mfx[w, col] < below and (best < 0 or W[w, W_DMG] * W[w, W_ROF] > W[best, W_DMG] * W[best, W_ROF]): best = w
    return best


@njit(cache=True)
def afflict(t, w, effect, level, W, fx, mfx, dis, state, more=0):
    """Puts the effect of a failed Resistance Roll on ship t. Repeats do not add up: the worst one counts.
    Returns the gun it struck, or -1."""
    struck = -1
    if effect == R_TARGETING:                 # one gunner or all of them, for a round or until cleared
        stays = level % 2 == 0
        if level <= 2:
            struck = strongest(t, W, mfx, M_JINX if stays else M_BRIEF, 1)
            if struck >= 0: mfx[struck, M_JINX if stays else M_BRIEF] = 1 if stays else 2
        else:
            for q in range(len(W)):
                if W[q, W_SHIP] == t: mfx[q, M_JINX if stays else M_BRIEF] = 1 if stays else 2
    elif effect == R_SYSTEMS: fx[t, F_VIRUS] = max(fx[t, F_VIRUS], level)
    elif effect == R_TRACTOR or effect == R_HARPOON:
        if level > fx[t, F_GRIP]: fx[t, F_GRIP] = level; fx[t, F_BY] = w + 1
    elif effect == R_GUNS:
        struck = strongest(t, W, mfx, M_WEAK, level)
        if struck >= 0: mfx[struck, M_WEAK] = level
    elif effect == R_BLIND: fx[t, F_BLIND] = max(fx[t, F_BLIND], level)
    else:
        dis[t] += 4 * level + more
        if level == 4: state[t] = 1
    return struck


@njit(cache=True)
def strike(i, t, w, effect, power, rnd, S, W, G, bp, dis, state, fx, mfx, first_dis, out, log, ln, tr, rec):
    """A resisted attack has hit: the target resists, and suffers whatever it fails to."""
    level = resist(t, effect, power, S, G, bp, tr)
    struck = afflict(t, w, effect, level, W, fx, mfx, dis, state, S[t, BRITTLE]) if level else -1
    if level:
        out[i, O_AFFECT] += 1
        if effect == R_HEAVY and first_dis[t] == 0: first_dis[t] = rnd
    if rec:
        L = note(log, ln, rnd, EV_RESIST)
        L[2] = i; L[3] = t; L[4] = w; L[5] = effect; L[6] = power; L[7] = tr[0]; L[8] = tr[1]; L[9] = tr[2]; L[10] = tr[3]; L[11] = tr[4]
        L[12] = level; L[13] = struck; L[14] = dis[t]; L[15] = state[t]


@njit(cache=True)
def let_go(rnd, W, pos, state, fx, mfx, log, ln, rec):
    """A tractor beam or harpoon lets go when its ship is out of the fight, and a beam when it cannot reach or has been shut down."""
    for t in range(len(pos)):
        if fx[t, F_GRIP] == 0: continue
        w = fx[t, F_BY] - 1; i = W[w, W_SHIP]
        if state[i] == 0 and (W[w, W_EFFECT] == R_HARPOON or (abs(pos[i] - pos[t]) * 1000 <= W[w, W_REACH] and mfx[w, M_WEAK] < 4)): continue
        fx[t, F_GRIP] = fx[t, F_BY] = 0
        if rec:
            L = note(log, ln, rnd, EV_RELEASE); L[2] = t; L[3] = w


@njit(cache=True)
def tied(i, to, W, pos, state, fx):
    """Whether a tractor beam or a harpoon's cable stops ship i from moving to tick `to`, which would open the range."""
    for j in range(len(pos)):
        if j == i or state[j] or abs(to - pos[j]) <= abs(pos[i] - pos[j]): continue
        w = fx[i, F_BY] - 1
        if w >= 0 and W[w, W_SHIP] == j and (fx[i, F_GRIP] >= 2 or W[w, W_EFFECT] == R_HARPOON): return True
        w = fx[j, F_BY] - 1                   # the cable ties the ship that fired it too
        if w >= 0 and W[w, W_SHIP] == i and W[w, W_EFFECT] == R_HARPOON: return True
    return False


@njit(cache=True)
def fight(seed, S, W, plans, G, out, log):
    """One fight. Returns the result, the rounds it took, how many log rows were used, and how it ended
    (BY_ESCAPE, BY_BOARDING, BY_AGREEMENT, BY_GIVING_UP or 0). The result is 1 if side 0 wins, 2 if side 1 wins,
    0 for the round limit, 3 if one side broke off and got away, 4 if both were knocked out."""
    np.random.seed(seed)
    G = G.copy(); S = S.copy(); W = W.copy()  # wounds and failed systems change these as the fight goes on
    ns, nw = S.shape[0], W.shape[0]
    pos = np.zeros(ns, np.int64)
    dp_lost = np.zeros(ns, np.int64); dis = np.zeros(ns, np.int64)
    bp = S[:, BP].copy(); field = S[:, FIELD].copy()
    state = np.zeros(ns, np.int64)            # 0 fighting, 1 crippled, 2 escaped
    far = np.zeros(ns, np.int64); burn = np.zeros(ns, np.int64)
    burning = np.zeros(ns, np.int64); fuel = G[G_FUEL] - 1 + S[:, EXTRA_FUEL]; burns = np.zeros(ns, np.int64)      # one burn went on getting up to speed
    fly = np.zeros(ns, np.int64); nitro = S[:, NITRO].copy()
    ammo_m = S[:, MISSILES].copy(); ammo_r = S[:, ROCKETS].copy()
    flares = S[:, FLARES].copy(); lent = np.zeros(ns, np.int64); fired = np.zeros(ns, np.int64)
    ammo = W[:, W_AMMO].copy(); passed = np.zeros(nw, np.int64); cleared = np.zeros(ns, np.int64)
    how = 0
    party = np.ones(ns, np.int64); first_dis = np.zeros(ns, np.int64)
    ready_at = np.zeros(nw, np.int64)
    for w in range(nw):                       # weapons that charge up start the battle uncharged
        if W[w, W_COOL] > 0 and not G[G_CHARGED]: ready_at[w] = 1 + W[w, W_COOL]
        if G[G_COLD] and S[W[w, W_SHIP], SIDE] == 1: ready_at[w] = max(ready_at[w], 1 + G[G_COLD])
    pilot_sp = np.zeros(ns, np.int64); move_sp = np.zeros(ns, np.int64); moved = np.zeros(ns, np.int64)
    off = np.zeros(ns, np.int64); dfn = np.zeros(ns, np.int64); target = np.zeros(ns, np.int64)
    hid = np.zeros(ns, np.int64); fired_dark = np.zeros(ns, np.int64); dodges = np.zeros(ns, np.int64); charge = np.zeros(ns, np.int64); sit = np.zeros(ns, np.int64)
    ew = np.zeros((ns, len(X)), np.int64); decoys = S[:, DECOYS].copy(); sensing = np.zeros((ns, 3), np.int64); dog = np.zeros(ns, np.int64)
    inits = np.zeros(nw, np.float64); shooting = np.zeros(nw, np.int64)
    bid = np.zeros(ns, np.float64); order = np.zeros(ns, np.int64); pulling = np.zeros(ns, np.int64)       # whether it burned nitro to pull loose
    fx = np.zeros((ns, 4), np.int64); mfx = np.zeros((nw, 5), np.int64); hx = np.zeros((ns, len(HARM)), np.int64); hx[:, A_PARTY] = 1; ammo_p = S[:, PARASITES].copy()
    resisted = False                          # whether anyone has a resisted attack, to save time when nobody does
    for w in range(nw): resisted |= W[w, W_EFFECT] > 0
    MM = 64                                   # missiles in flight: target, distance, damage, fuel, armed, dogfight range, launcher, blast, Intensity, size (100 for a Pinnace's), speed, penalty to shoot it down
    for w in range(nw): MM += W[w, W_SALVO] * (W[w, W_AMMO] if W[w, W_AMMO] else G[G_MFUEL] + 2)      # room for every pack in the fight
    ms = np.zeros((MM, 13), np.int64); ms[:, 0] = -1
    slots = np.zeros(1, np.int64)             # missile slots used so far
    claimed = np.zeros((ns, ns), np.int64)      # the battery + 1 that has fired at each ship this round, one row per ship firing
    ln = np.zeros(1, np.int64); tr = np.zeros(9, np.int64)
    rec = log.shape[0] > 1                    # building log rows costs time, so skip it in long runs
    for i in range(ns):
        pos[i] = 0 if S[i, SIDE] == 0 else G[G_START]
        if G[G_FLANK] and S[i, SIDE] == 0 and i % 2 == 1: pos[i] = 2 * G[G_START]
        if S[i, SHELL]: S[i, MOVE] -= 1; S[i, OFF] -= 1; S[i, DEF] -= 1
    pool = S[:, EVADE].copy(); shown = np.zeros(ns, np.int64); lit_until = np.zeros(ns, np.int64); stash = np.zeros(ns, np.int64); flee = np.zeros(ns, np.int64)
    dc = np.zeros((64, 2), np.int64); dcn = 0       # depth charges: tick, and the round they go off
    if G[G_COLD]:
        for i in range(ns):
            if S[i, SIDE] == 1: stash[i] = field[i]; field[i] = 0
    home = pos.copy()
    boosted = np.zeros(ns, np.int64); boomed = np.zeros(ns, np.int64)      # the last round each ship boosted its engines, and whether it has exploded
    run = np.zeros(ns, np.int64); touched = np.zeros(ns, np.int64)
    result = 0
    rnd = 0; low = 0; high = 0
    while rnd < G[G_MAX]:
        rnd += 1
        ends = G[G_LINE] > 0                   # whether the Position Line has ends this round
        for i in range(ns):
            if S[i, STATION] or (state[i] == 0 and (run[i] or S[i, GOAL] == ESCAPE)): ends = False
        G[G_CLOSING] = min(G[G_TRACK_MAX], 1 + (rnd - G[G_TRACK]) // G[G_TRACK_EVERY]) if G[G_TRACK] and rnd >= G[G_TRACK] else 0
        if rec:
            note_states(log, ln, rnd, pos, dp_lost, bp, field, dis, state, far, ammo_m, ammo_r, nitro, fly, burn, run, decoys, ew, W, fx, mfx, hx, fuel)
        for i in range(ns):
            if state[i]: continue
            if stash[i] and rnd > G[G_COLD] * S[i, SIDE]:      # a power field comes back once the ship stops hiding, or its crew has woken up
                field[i] = min(S[i, FIELD], field[i] + stash[i]); stash[i] = 0
                if rec:
                    L = note(log, ln, rnd, EV_RAISED); L[2] = i; L[3] = field[i]
            if S[i, SHELL] and bp[i] <= 0:     # a polymer shell that is used up breaks away
                S[i, SHELL] = 0; S[i, MOVE] += 1; S[i, OFF] += 1; S[i, DEF] += 1
                if rec:
                    L = note(log, ln, rnd, EV_SHED); L[2] = i
        if ends:                               # the courses converge
            lost = 1 + (rnd - G[G_LINE]) // G[G_LINE_EVERY] if rnd >= G[G_LINE] else 0
            wide = max(min(G[G_LINE_MIN], G[G_START]), G[G_START] - lost); low = (G[G_START] - wide + 1) // 2; high = low + wide; shoved = 0
            for i in range(ns):
                if state[i] == 0 and (pos[i] < low or pos[i] > high): pos[i] = min(high, max(low, pos[i])); shoved += 1
        if rec and ((ends and rnd >= G[G_LINE]) or G[G_CLOSING]):
            L = note(log, ln, rnd, EV_CONVERGE); L[2] = low if ends else -1; L[3] = high if ends else -1; L[4] = G[G_CLOSING]; L[5] = shoved if ends else 0
        if resisted:
            let_go(rnd, W, pos, state, fx, mfx, log, ln, rec)
            for w in range(nw): mfx[w, M_BRIEF] = max(0, mfx[w, M_BRIEF] - 1)
        # ---- pre-round: a ship trying to escape gets away after 3 rounds at 11 or more ticks
        for i in range(ns):
            if state[i] == 0 and (S[i, GOAL] == ESCAPE or run[i]) and (far[i] >= 3 or hid[i] >= 2):       # or, gone dark, 2 rounds unseen
                state[i] = 2
                if rec:
                    L = note(log, ln, rnd, EV_ESCAPE); L[2] = i; L[3] = far[i] < 3
        result = verdict(S, state)
        if result: break
        stay = 0                               # combat also ends when nobody left wants to go on
        for i in range(ns):
            if state[i] == 0 and S[i, GOAL] != ESCAPE and not run[i]: stay += 1
        if stay == 0:
            if rec:
                L = note(log, ln, rnd, EV_LEAVE); L[2] = abs(pos[0] - pos[ns - 1])
            for i in range(ns):
                if state[i] == 0: state[i] = 2
            how = BY_AGREEMENT; result = 3; break
        if rnd % 10 == 1 and rnd > 1:          # every 10 rounds of combat use up a burn of fuel
            for i in range(ns):
                if state[i] == 0:
                    if fuel[i] > 0: fuel[i] -= 1; out[i, O_FUEL] += 1
                    elif G[G_DRY] and not S[i, STATION]: state[i] = boomed[i] = 1      # it drifts, and does not explode
                    if rec:
                        L = note(log, ln, rnd, EV_FUEL); L[2] = i; L[3] = fuel[i]; L[4] = state[i]
            result = verdict(S, state)
            if result: break

        # ---- missiles that reached 0 km last round go off. How far a ship got from one depends on how it flew then
        for k in range(slots[0]):
            t = ms[k, 0]
            if t < 0: continue
            if state[t]:
                ms[k, 0] = -1; continue
            if ms[k, 4] == 0: continue
            if ms[k, 5] - G[G_MOFF] + dfn[t] > 0:   # evaded this round; it comes around again
                ms[k, 5] = np.random.randint(0, 6); ms[k, 3] -= 1
                if rec:
                    note_missile(log, ln, rnd, k, t, ms, M_EVADED if ms[k, 3] > 0 else M_SPENT if ms[k, 8] else M_BLAST, G[G_MOFF], dfn[t])
                if ms[k, 3] <= 0 and ms[k, 8]: ms[k, 0] = -1      # a parasite has to touch the ship
                elif ms[k, 3] <= 0:            # out of fuel beside its target: the blast still reaches it
                    d = damage_done(ms[k, 7], False, 0, 0, tr); ms[k, 0] = -1
                    if rec:
                        note_damage(log, ln, rnd, ms[k, 6], t, -1, ms[k, 7], 0, 0, 0, 0, tr, d)
                    hurt(t, ms[k, 6], d, ms[k, 7], False, rnd, S, W, G, field, bp, dp_lost, dis, state, hx, mfx, first_dis, out, log, ln, tr)
                continue
            if ew[t, X_DECOY] > 0 and np.random.randint(1, 7) <= G[G_DECOY]:
                ew[t, X_DECOY] = 0             # it takes the decoy instead
                if rec:
                    note_missile(log, ln, rnd, k, t, ms, M_FOOLED, G[G_MOFF], dfn[t])
                ms[k, 0] = -1
                continue
            if rec:
                note_missile(log, ln, rnd, k, t, ms, M_HIT, G[G_MOFF], dfn[t])
            if ms[k, 8]:
                ms[k, 0] = -1; out[ms[k, 6], O_MHIT] += 1
                strike(ms[k, 6], t, -1, R_HEAVY, ms[k, 8], rnd, S, W, G, bp, dis, state, fx, mfx, first_dis, out, log, ln, tr, rec)
                continue
            d = damage_done(ms[k, 2], False, 0, G[G_MMOD], tr)
            if rec:
                note_damage(log, ln, rnd, ms[k, 6], t, -1, ms[k, 2], 0, 0, 0, G[G_MMOD], tr, d)
            ms[k, 0] = -1
            out[ms[k, 6], O_MHIT] += 1
            hurt(t, ms[k, 6], d, ms[k, 2], False, rnd, S, W, G, field, bp, dp_lost, dis, state, hx, mfx, first_dis, out, log, ln, tr)
            if ms[k, 12] and state[t] == 0:    # strange matter burns on
                hx[t, A_FIRE] = max(hx[t, A_FIRE], ms[k, 12]); hx[t, A_LIT] = ms[k, 6]
                if rec:
                    L = note(log, ln, rnd, EV_IGNITE); L[2] = t; L[3] = ms[k, 6]; L[4] = hx[t, A_FIRE]
        for i in range(ns):                    # fires burn on inside the hull, where fields and armor are no help
            if state[i] or hx[i, A_FIRE] <= 0: continue
            d = damage_done(hx[i, A_FIRE], False, 0, 4, tr)
            if rec:
                L = note(log, ln, rnd, EV_BURNING); L[2] = i; L[3] = hx[i, A_FIRE]; L[4] = tr[0]; L[5] = d
            hurt(i, hx[i, A_LIT], d, hx[i, A_FIRE], True, rnd, S, W, G, field, bp, dp_lost, dis, state, hx, mfx, first_dis, out, log, ln, tr)
        for i in range(ns):                    # a grapple comes to nothing once either ship is out of the fight
            t = hx[i, A_DOCK] - 1
            if t >= 0 and (state[i] or state[t]): undock(i, t, rnd, hx, log, ln, rec)
        explode(boomed, pos, 0, rnd, S, W, G, field, bp, dp_lost, dis, state, hx, mfx, first_dis, out, log, ln, tr)
        result = verdict(S, state)
        if result: break

        if rnd == BARE_ROUND:
            for i in range(ns):
                if state[i] or S[i, BARE] == 0: continue
                if rec: L = note(log, ln, rnd, EV_EXPOSED); L[2] = i; L[3] = S[i, BARE]
                crew_hit(i, S[i, BARE], S, W, hx, mfx, rnd, log, ln)

        # ---- choose targets, read the situation
        for i in range(ns):
            if state[i]: continue
            best, bd, bh = -1, 10**9, -1
            for j in range(ns):
                if state[j] == 0 and S[j, SIDE] != S[i, SIDE]:
                    d = abs(pos[i] - pos[j]); h = dp_lost[j] * 1000 // S[j, DP] + dis[j] * 100
                    if d < bd or (d == bd and h > bh):
                        best, bd, bh = j, d, h
            target[i] = best
        for i in range(ns):
            if state[i]: continue
            t = target[i]
            s = 2 if dis[i] >= 4 else 1 if dis[t] >= 4 else 0
            for who in range(2):
                q = i if who == 0 else t
                slow = 0; charging = 0
                for w in range(nw):
                    if W[w, W_SHIP] == q and W[w, W_COOL] + W[w, W_AMMO] > 0:
                        slow += 1
                        if ready_at[w] > rnd: charging += 1
                if slow and 2 * charging >= slow:
                    s += 3 if who == 0 else 6
            sit[i] = s
            if rec:
                L = note(log, ln, rnd, EV_SITUATION); L[2] = i; L[3] = t; L[4] = s; L[5] = abs(pos[i] - pos[t])

        # ---- initiative phase
        for i in range(ns):
            if state[i]: continue
            p = plans[S[i, GROUP], sit[i]]
            if S[i, GOAL] == CRIPPLE_OR_RUN and run[i] == 0 and 100 * dp_lost[i] >= p[P_RUN] * S[i, DP]:
                run[i] = 1
                if rec:
                    L = note(log, ln, rnd, EV_RUN); L[2] = i; L[3] = dp_lost[i]
            hx[i, A_GAMBLE] = p[P_GAMBLE] if G[G_GAMBLE] else NO_GAMBLE
            move_sp[i] = 0; moved[i] = min(0, S[i, MOVE]); lent[i] = 0; fired[i] = 0; cleared[i] = 0
            help_to = -1
            if S[i, CAPT_LV] > 0:                 # a successful Tactics roll adds the captain's level to one crew roll
                die = roll(); help_to = p[P_CAPT]
                lent[i] = S[i, CAPT_LV] if die + S[i, CAPT] >= 10 else 0      # their level, however well it went
                if rec:
                    L = note(log, ln, rnd, EV_CAPTAIN)
                    L[2] = i; L[3] = die; L[4] = S[i, CAPT]; L[5] = die + S[i, CAPT] - 10; L[6] = help_to; L[7] = lent[i]
            act = E_BOOST if run[i] and p[P_ENG] != E_BURN else p[P_ENG]
            if act == E_FLY or act == E_FLY2: act = E_FLY if S[i, FLYWHEEL] and flywheel_level(fly[i]) < (1 if act == E_FLY else 2) else E_BOOST
            if act == E_WEAPON and charge[i] >= 20: act = E_BOOST      # the grid is full
            if act == E_BURN and abs(abs(pos[i] - pos[target[i]]) - (30 if run[i] else p[P_RANGE])) < BURN_AT[p[P_BURN]]: act = E_BOOST    # not worth the fuel
            if hx[i, A_HELD] and G[G_BREAK]: act = E_BURN      # to help it pull loose
            if act == E_BURN and burn[i] == 0:
                desperate = dis[i] >= 4 or hx[i, A_HELD] > 0 or 100 * dp_lost[i] >= G[G_DESPERATE] * S[i, DP]
                t = target[i]; chase = run[i] or run[t] or S[i, GOAL] == ESCAPE or S[t, GOAL] == ESCAPE
                if fuel[i] <= 0 or not (chase or hx[i, A_HELD] or G[G_ATTACK]) or (burns[i] >= G[G_BURN_LIMIT] + S[i, EXTRA_FUEL] and not desperate): act = E_BOOST
            if hx[i, A_ENGINE]: act = E_NONE      # nothing to boost or charge
            crewed = S[i, ENG_LV] > 0             # level 0 means nobody is at the engines
            before = dis[i] + fx[i, F_VIRUS]; ease = 0; extra = lent[i] if help_to == TO_ENGINEER else 0
            repairing = crewed and dis[i] > hx[i, A_LASTING] and dis[i] >= p[P_FIX]
            stuck = 0; what = 0; which = -1       # the worst of what the engineer can break the ship free of
            if resisted and crewed and p[P_FREE] != NEVER_FREE and not (repairing and p[P_FREE] == REPAIR_FIRST):
                if fx[i, F_GRIP] > stuck: stuck = fx[i, F_GRIP]; what = 0; which = fx[i, F_BY] - 1
                for w in range(nw):
                    if W[w, W_SHIP] == i and mfx[w, M_WEAK] > stuck: stuck = mfx[w, M_WEAK]; what = 1; which = w
                if fx[i, F_BLIND] > stuck: stuck = fx[i, F_BLIND]; what = 2; which = -1
                if stuck: repairing = False; act = E_NONE
            work = 0                              # fire first, then restarting what has failed: 1 fire, 2 engine, 3 sensors, 4 guns
            if crewed and hx[i, A_FIRE] > 0: work = 1
            elif crewed and p[P_REBOOT] != NO_REBOOT and not (repairing and p[P_REBOOT] == MEND_FIRST):
                for a, b in ((4, A_GUNS), (3, A_SENSORS), (2, A_ENGINE)):
                    if 0 < hx[i, b] < GONE: work = a
            if work: repairing = False; stuck = 0; act = E_NONE
            die = roll() if crewed else -1
            if not repairing and not work: ease = eased(-before, S[i, ENG_LV])    # damage control alone ignores disruption
            m = die + S[i, ENG] + ease + extra - 10 if crewed else -99
            fixed = 0; assist = 0
            counts = ((act == E_FLY and S[i, FLYWHEEL]) or (act == E_SHIELD and S[i, RECHARGE])
                      or (act == E_WEAPON and S[i, CAPACITOR]))        # work an assistant can add to
            helper = crewed and S[i, ASST_LV] > 0
            if helper and dis[i] <= hx[i, A_LASTING] and counts and m >= 0:
                adie = roll(); am = adie + S[i, ASST] - 10
                if am >= 0: assist = S[i, ASST_LV]
                if rec: note_assistant(log, ln, rnd, i, S, adie, 0, am, act, 0, 0)
            if work:                              # Damage Control, so disruption does not count
                which = -1
                if work == 1: hx[i, A_FIRE] = left = max(0, hx[i, A_FIRE] - 50 * max(0, m))
                else:
                    a = A_ENGINE if work == 2 else A_SENSORS if work == 3 else A_GUNS
                    hx[i, a] = left = max(0, hx[i, a] - max(0, m))
                    if left == 0 and work == 3:
                        for w in range(nw):
                            if W[w, W_SHIP] == i: W[w, W_GUN] += hx[i, A_BLUR]
                        hx[i, A_BLUR] = 0
                    if work == 4:
                        for w in range(nw):
                            if W[w, W_SHIP] == i and mfx[w, M_DOWN] == 1:
                                which = w
                                if left == 0: mfx[w, M_DOWN] = 0
                if rec:
                    L = note(log, ln, rnd, EV_FIX)
                    L[2] = i; L[3] = work; L[4] = which; L[5] = die; L[6] = S[i, ENG]; L[7] = extra; L[8] = m; L[9] = left
            elif stuck:                           # a success undoes one step, and another for every 3 points
                left = max(0, stuck - 1 - m // 3) if m >= 0 else stuck
                if what == 0:
                    fx[i, F_GRIP] = left
                    if left == 0: fx[i, F_BY] = 0
                elif what == 1: mfx[which, M_WEAK] = left
                else: fx[i, F_BLIND] = left
                if rec:
                    L = note(log, ln, rnd, EV_FREE)
                    L[2] = i; L[3] = what; L[4] = which; L[5] = die; L[6] = S[i, ENG]; L[7] = before; L[8] = ease; L[9] = extra; L[10] = m; L[11] = stuck; L[12] = left
            elif repairing:
                fixed = max(0, m) // (1 + S[i, WORN])      # each success point repairs 1, or every second one with worn-out parts
                if fixed > 0:
                    fixed = min(fixed, dis[i] - hx[i, A_LASTING]); dis[i] -= fixed
            elif m >= 0:
                m += assist
                if act == E_BOOST or act == E_BURN: boosted[i] = rnd
                if act == E_BOOST: move_sp[i] = S[i, ENG_LV] + (2 * flywheel_level(fly[i]) if S[i, FLYWHEEL] else 0)
                elif act == E_BURN and burn[i] == 0:
                    burn[i] = G[G_BURN]; fuel[i] -= 1; burns[i] += 1; out[i, O_FUEL] += 1; out[i, O_BURN] += 1
                elif act == E_FLY and S[i, FLYWHEEL]:
                    fly[i] += m
                elif act == E_SHIELD and S[i, RECHARGE]:
                    field[i] = min(S[i, FIELD], field[i] + S[i, FIELD] * m // 10)
                elif act == E_WEAPON and S[i, CAPACITOR]: charge[i] = min(20, charge[i] + m)
                m -= assist
            if rec and not stuck and not work:
                L = note(log, ln, rnd, EV_ENGINEER)
                L[2] = i; L[3] = act; L[4] = repairing; L[5] = die; L[6] = S[i, ENG]; L[7] = m; L[8] = fixed; L[9] = dis[i]
                L[10] = move_sp[i]; L[11] = fly[i]; L[12] = field[i]; L[13] = charge[i]; L[14] = burn[i]
                L[15] = before; L[16] = ease; L[17] = extra; L[18] = assist; L[19] = fuel[i]; L[20] = burns[i]
            if helper and dis[i] > hx[i, A_LASTING]:             # an assistant repairs whatever the engineer is doing
                adie = roll(); am = adie + S[i, ASST] - 10
                mended = min(dis[i] - hx[i, A_LASTING], S[i, ASST_LV]) if am >= 0 else 0
                dis[i] -= mended
                if rec: note_assistant(log, ln, rnd, i, S, adie, 0, am, -1, mended, dis[i])
            burning[i] = burn[i] > 0
            if burn[i] > 0 and not hx[i, A_ENGINE]: move_sp[i] += 8
            if not hx[i, A_ENGINE]: move_sp[i] += S[i, THRUST]
            die = roll()
            extra = lent[i] if help_to == TO_PILOT else 0
            sick = dis[i] + fx[i, F_VIRUS]         # a systems virus is one more penalty on every roll
            wild = S[i, LOOSE] if dis[i] > 0 else 0      # a loose governor makes a disrupted ship harder to fly
            m = die + S[i, PILOT] + eased(-sick - wild, S[i, PILOT_LV]) + extra - 10
            pilot_sp[i] = max(0, m)
            dodges[i] = max(0, (S[i, PILOT_REA] - 5) // 5)
            if S[i, SIDE] == 1 and rnd <= G[G_GREEN]: move_sp[i] = 0; dodges[i] = 0
            if S[i, SIDE] == 1 and rnd <= G[G_STUN]: pilot_sp[i] = 0; move_sp[i] = 0; dodges[i] = 0
            if hx[i, A_ENGINE]: pilot_sp[i] = move_sp[i] = 0      # tumbling. A pilot flying alone can still fire
            if hx[i, A_ENGINE] and not S[i, SOLO]: dodges[i] = 0
            if rec:
                L = note(log, ln, rnd, EV_PILOT)
                L[2] = i; L[3] = die; L[4] = S[i, PILOT]; L[5] = sick; L[6] = eased(-sick - wild, S[i, PILOT_LV]); L[7] = m
                L[8] = pilot_sp[i]; L[9] = move_sp[i]; L[10] = dodges[i]; L[11] = burning[i]; L[12] = extra; L[13] = wild
            die = roll()
            extra = lent[i] if help_to == TO_SENSORS else 0
            sensing[i, 0] = die; sensing[i, 1] = extra; sensing[i, 2] = 0
            ew[i, X_SENS] = die + S[i, SENS] + eased(-sick - 2 * fx[i, F_BLIND], S[i, SENS_LV]) + extra - 10
            left = dodges[i] * 5 if S[i, SOLO] else S[i, SENS_REA]      # a pilot flying alone has one pool of REA
            if fx[i, F_BLIND] == 4: left = 0       # nothing to work with
            infected = fx[i, F_VIRUS] > 0
            if resisted:
                for w in range(nw): infected |= W[w, W_SHIP] == i and mfx[w, M_JINX] > 0
            near = 10**9
            for j in range(ns):
                if state[j] == 0 and S[j, SIDE] != S[i, SIDE]: near = min(near, abs(pos[i] - pos[j]))
            quiet = S[i, DARK] > 0 and rnd > shown[i] and near >= 2 and not burning[i]
            for job, fitted in ((J_DARK, quiet), (J_RADAR, S[i, RADAR] > 0), (J_PURGE, infected), (J_SUITE, S[i, SUITE] > 0), (J_ECM, S[i, ECM] > 0), (J_JAM, S[i, JAMMER] > 0),
                                (J_DECOY, decoys[i] > 0 and ew[i, X_DECOY] == 0)):
                cost = job_cost(job, G)
                if fitted and left >= cost and p[P_SENSE] & job:
                    left -= cost; sensing[i, 2] |= job
                    if S[i, SOLO]: dodges[i] = left // 5; left = dodges[i] * 5
            ew[i, X_LEFT] = left
            ew[i, X_JAMS] = S[i, JAMMER] * G[G_JAM] if sensing[i, 2] & J_JAM and ew[i, X_SENS] >= 0 else 0
            if help_to != TO_GUNNER: lent[i] = 0   # what is left helps the first shot at the enemy
            pulling[i] = 0
            if nitro[i] > 0 and not hx[i, A_ENGINE]:
                gap = abs(abs(pos[i] - pos[target[i]]) - (30 if run[i] else p[P_RANGE]))
                held = hx[i, A_HELD] > 0 and G[G_BREAK] > 0; pulling[i] = held
                if held or gap >= pilot_sp[i] + move_sp[i] + 2:
                    nitro[i] -= 1; move_sp[i] += 4; out[i, O_NITRO] += 1
                    if rec:
                        L = note(log, ln, rnd, EV_NITRO); L[2] = i; L[3] = nitro[i]
            if burn[i] > 0: burn[i] -= 1
        for i in range(ns):                   # every operator has rolled, so now the jammers bite
            if state[i]: continue
            jam = 0
            for j in range(ns):                   # a level 3 operator works through any jammer
                if state[j] == 0 and S[j, SIDE] != S[i, SIDE] and S[i, SENS_LV] < 3: jam = max(jam, ew[j, X_JAMS] * (2 if S[i, OLD] else 1))
            ew[i, X_JAMMED] = jam; ease = eased(-dis[i] - fx[i, F_VIRUS] - 2 * fx[i, F_BLIND] - jam, S[i, SENS_LV])
            m = sensing[i, 0] + S[i, SENS] + ease + sensing[i, 1] - 10; ew[i, X_SENS] = m; jobs = sensing[i, 2]
            ew[i, X_SUITE] = m if jobs & J_SUITE else -99
            ew[i, X_ECM] = m if jobs & J_ECM else -99
            ew[i, X_LEVEL] = S[i, ECM]; ew[i, X_RADAR] = S[i, SENS_LV] if jobs & J_RADAR and m >= 0 else 0; ew[i, X_DARK] = 0
            if jobs & J_DARK and m >= 0:
                ew[i, X_DARK] = m + 1; out[i, O_DARK] += 1
                stash[i] += field[i]; field[i] = 0
            ew[i, X_HIDE] = G[G_HIDE] if S[i, STEALTH] and not burning[i] and lit_until[i] < rnd else 0      # a Hard Burn lights the ship up
            if jobs & J_DECOY:
                decoys[i] -= 1; out[i, O_DECOY] += 1
                if m >= 0: ew[i, X_DECOY] = m + 1
            if rec:
                L = note(log, ln, rnd, EV_SENSORS)
                L[2] = i; L[3] = sensing[i, 0]; L[4] = S[i, SENS]; L[5] = dis[i] + fx[i, F_VIRUS]; L[6] = ease; L[7] = m; L[8] = sensing[i, 1]
                L[9] = jam; L[10] = jobs; L[11] = decoys[i]
            if rec and ew[i, X_DARK]:
                L = note(log, ln, rnd, EV_DARK); L[2] = i; L[3] = m
            if jobs & J_PURGE and m >= 0:         # as with breaking free, one step and another for every 3 points
                fx[i, F_VIRUS] = max(0, fx[i, F_VIRUS] - 1 - m // 3)
                for w in range(nw):
                    if W[w, W_SHIP] == i: mfx[w, M_JINX] = 0
                if rec:
                    L = note(log, ln, rnd, EV_PURGE); L[2] = i; L[3] = m; L[4] = fx[i, F_VIRUS]
            if fx[i, F_GRIP]:                     # being held costs movement
                a = min(G[G_GRIP], move_sp[i]); b = min(G[G_GRIP] - a, pilot_sp[i]); move_sp[i] -= a; pilot_sp[i] -= b
                if rec:
                    L = note(log, ln, rnd, EV_HELD); w = fx[i, F_BY] - 1
                    L[2] = i; L[3] = W[w, W_SHIP]; L[4] = w; L[5] = fx[i, F_GRIP]; L[6] = a + b
        if G[G_BREAK]:                        # ---- ships that are locked together struggle, before anyone moves
            for i in range(ns):
                t = hx[i, A_HELD] - 1
                if t < 0 or state[i] or hx[t, A_BRIDGE]: continue
                loose = struggle(i, t, False, False, pulling, burning, dodges, rnd, S, G, hx, log, ln, rec)
                if loose or plans[S[t, GROUP], sit[t], P_TOUCH] != GRAPPLE_TIGHT or hx[t, A_CLAMP] >= 4: continue
                if not struggle(t, i, True, False, pulling, burning, dodges, rnd, S, G, hx, log, ln, rec):
                    struggle(i, t, False, True, pulling, burning, dodges, rnd, S, G, hx, log, ln, rec)
        passed[:] = 0; claimed[:] = 0
        for w in range(nw):                   # initiative, with a random tie-break
            die = roll()
            inits[w] = -(die + W[w, W_INIT] + np.random.random() * 0.9)
            if rec:
                L = note(log, ln, rnd, EV_INIT); L[2] = W[w, W_SHIP]; L[3] = w; L[4] = die; L[5] = W[w, W_INIT]
        rank_into(shooting, inits)

        # ---- missiles close in
        screens = S[:, SCREEN].copy()
        for k in range(slots[0]):
            t = ms[k, 0]
            if t < 0: continue
            if state[t]:
                ms[k, 0] = -1; continue
            if ms[k, 4]: continue
            if screens[t] > 0:                 # a missile screen gets one shot at each on its way in
                screens[t] -= 1; die = roll(); m = die + G[G_SCREEN] + ms[k, 11] - 10
                if m >= 0: ms[k, 0] = -1
                if rec:
                    L = note(log, ln, rnd, EV_SCREEN); L[2] = t; L[3] = k; L[4] = die; L[5] = G[G_SCREEN]; L[6] = ms[k, 11]; L[7] = m; L[8] = screens[t]
                if m >= 0: continue
            if ew[t, X_DARK] and (state[ms[k, 6]] or unseen(ms[k, 6], t, ew)):      # nobody guides it to a ship its launcher cannot see
                ms[k, 0] = -1
                if rec:
                    L = note(log, ln, rnd, EV_LOSTLOCK); L[2] = k; L[3] = t
                continue
            ms[k, 1] -= ms[k, 10]; ms[k, 3] -= 1
            if ms[k, 1] <= 0:
                ms[k, 1] = 0; ms[k, 4] = 1; ms[k, 5] = np.random.randint(0, 6)
                if rec:
                    note_missile(log, ln, rnd, k, t, ms, M_ARRIVED, G[G_MOFF], dfn[t])
            elif ms[k, 3] <= 0:
                ms[k, 0] = -1
                if rec:
                    note_missile(log, ln, rnd, k, t, ms, M_SPENT, G[G_MOFF], dfn[t])
            else:
                if rec:
                    note_missile(log, ln, rnd, k, t, ms, M_CLOSER, G[G_MOFF], dfn[t])
        retarget(S, state, pos, target)

        # ---- maneuver bidding: lowest total first, one tick at a time
        for i in range(ns): bid[i] = pilot_sp[i] + move_sp[i] + np.random.random() * 0.9
        rank_into(order, bid)                 # ties go either way at random
        for i in order:
            if state[i]: continue
            if rec:
                L = note(log, ln, rnd, EV_BID); p = plans[S[i, GROUP], sit[i]]
                L[2] = i; L[3] = pilot_sp[i] + move_sp[i]; L[4] = 30 if run[i] else p[P_RANGE]
                L[5] = abs(pos[i] - pos[target[i]]); L[6] = 0 if run[i] else p[P_RESERVE]; L[7] = target[i]
        turn = 0
        while True:                            # an overrun breaks into movement: both ships fire, then it goes on
            passing = -1
            busy = True
            while busy and passing < 0:
                busy = False; turn += 1
                for i in order:
                    if state[i]: continue
                    t = target[i]; p = plans[S[i, GROUP], sit[i]]
                    want = 30 if run[i] else p[P_RANGE]; d = abs(pos[i] - pos[t])
                    if d == want: continue
                    away = -1 if (pos[i] < pos[t] or (pos[i] == pos[t] and S[i, SIDE] == 0)) else 1
                    step = away if d < want else -away
                    if G[G_FLANK] and want == 30:      # surrounded and running: pick a way out and stick to it
                        if flee[i] == 0:
                            a = 0
                            for j in range(ns):
                                if state[j] == 0 and S[j, SIDE] != S[i, SIDE]: a += 1 if pos[j] < pos[i] else -1
                            flee[i] = 1 if a > 0 else -1 if a < 0 else away
                        step = flee[i]
                    if ew[i, X_DARK] and moved[i] >= S[i, MOVE]: continue
                    if hx[i, A_ENGINE] or hx[i, A_DOCK] or hx[i, A_HELD]: continue
                    if S[i, STATION] and abs(pos[i] + step - home[i]) > S[i, LEASH]: continue
                    if ends and (pos[i] + step < low or pos[i] + step > high): continue
                    if resisted and (fx[i, F_GRIP] >= 3 or tied(i, pos[i] + step, W, pos, state, fx)): continue
                    cost = 1 if moved[i] < S[i, MOVE] and fx[i, F_GRIP] < 2 and not S[i, STATION] else 2
                    if moved[i] < 0: cost -= 2 * moved[i]      # a damaged hull has to buy its way back to 0 first
                    if pilot_sp[i] + move_sp[i] - (0 if run[i] else p[P_RESERVE]) < cost or moved[i] >= S[i, MOVE] + G[G_PAST]: continue
                    if cleared[i] == 0:        # leaving a tick that an enemy is in lets both of them fire first
                        for j in range(ns):
                            if state[j] == 0 and S[j, SIDE] != S[i, SIDE] and pos[j] == pos[i]: passing = i
                        if passing >= 0: break
                    a = min(cost, move_sp[i]); move_sp[i] -= a; pilot_sp[i] -= cost - a
                    if rec:
                        L = note(log, ln, rnd, EV_TICK); L[2] = i; L[3] = pos[i]
                    pos[i] += step
                    moved[i] = max(0, moved[i]) + 1; busy = True; cleared[i] = 0
                    for j in range(ns):
                        if S[j, SIDE] != S[i, SIDE] and pos[j] == pos[i]: cleared[j] = 0
                    if rec:
                        L[4] = pos[i]; L[5] = cost; L[6] = a; L[7] = pilot_sp[i]; L[8] = move_sp[i]; L[9] = t; L[10] = turn

            if passing >= 0:
                i = passing; cleared[i] = 1; off[i] = dfn[i] = 0
                for j in range(ns):
                    if state[j] or S[j, SIDE] == S[i, SIDE] or pos[j] != pos[i]: continue
                    one = min(i, j); dog[one] = np.random.randint(0, 6); off[j] = dfn[j] = 0
                    if rec:
                        L = note(log, ln, rnd, EV_OVERRUN); L[2] = i; L[3] = j; L[4] = dog[one]; L[5] = dog[one]
            else:
                # ---- tactical allocation
                for i in range(ns):
                    if state[i]: continue
                    sp = pilot_sp[i] + move_sp[i]; o = min(0, S[i, OFF]); f = min(0, S[i, DEF]); had = sp
                    joined = hx[i, A_DOCK] > 0 or hx[i, A_HELD] > 0
                    if joined: sp = 0; o = 0; f = 0                    # neither ship can maneuver while they are locked together
                    if burning[i] and S[i, PILOT_LV] <= 1: sp = 0   # a level 1 pilot can only hang on in a Hard Burn
                    lo, ld = S[i, OFF], S[i, DEF]
                    if fx[i, F_GRIP] >= 3: lo //= 2; ld //= 2          # held fast
                    if fx[i, F_GRIP] == 4: sp = 0                      # its engines are shut down
                    mo, md = lo + G[G_PAST], ld + G[G_PAST]
                    po = DEFENSE if run[i] else plans[S[i, GROUP], sit[i], P_POST]
                    if po == BALANCED:
                        while True:
                            a, b = o, f
                            sp, o = spend(sp, min(mo, o + 1), lo, o)
                            sp, f = spend(sp, min(md, f + 1), ld, f)
                            if a == o and b == f: break
                    elif po == OFFENSE:
                        sp, o = spend(sp, lo, lo, o); sp, f = spend(sp, ld, ld, f)
                        sp, o = spend(sp, mo, lo, o); sp, f = spend(sp, md, ld, f)
                    else:
                        sp, f = spend(sp, ld, ld, f); sp, o = spend(sp, lo, lo, o)
                        sp, f = spend(sp, md, ld, f); sp, o = spend(sp, mo, lo, o)
                    off[i] = o; dfn[i] = f; dog[i] = 0 if joined else np.random.randint(0, 6)
                    near = 10**9
                    for j in range(ns):
                        if state[j] == 0 and S[j, SIDE] != S[i, SIDE]: near = min(near, abs(pos[i] - pos[j]))
                    far[i] = far[i] + 1 if near >= G[G_CLEAR] and fx[i, F_GRIP] < 2 and not hx[i, A_ENGINE] else 0
                    if near == 0: touched[i] = 1
                    out[i, O_RSUM] += near; out[i, O_RN] += 1
                    if rec:
                        L = note(log, ln, rnd, EV_ALLOCATE)
                        L[2] = i; L[3] = had; L[4] = o; L[5] = f; L[6] = near; L[7] = po; L[8] = far[i]
                        L[9] = burning[i] and S[i, PILOT_LV] <= 1
                for i in range(ns):                        # what hides, what is lit up, and who shares sensors
                    if state[i]: continue
                    why = -1
                    for j in range(ns):
                        if ew[i, X_DARK] and state[j] == 0 and S[j, SIDE] != S[i, SIDE] and pos[j] == pos[i]: why = BY_CONTACT
                    for q in range(dcn):
                        if dc[q, 1] == rnd and abs(dc[q, 0] - pos[i]) <= 1: why = BY_CHARGE; ew[i, X_HIDE] = 0; lit_until[i] = rnd + 1
                    if why >= 0:
                        shown[i] = max(shown[i], rnd + 1)
                        if rec and (ew[i, X_DARK] or S[i, STEALTH]):
                            L = note(log, ln, rnd, EV_SHOWN); L[2] = i; L[3] = why
                        ew[i, X_DARK] = 0
                    if ew[i, X_DARK] and fx[i, F_GRIP] < 2:
                        lost = True
                        for j in range(ns): lost &= state[j] > 0 or S[j, SIDE] == S[i, SIDE] or unseen(j, i, ew)
                        hid[i] = hid[i] + 1 if lost else 0
                    else: hid[i] = 0
                    if S[i, LINK] and plans[S[i, GROUP], sit[i], P_GIVE] and state[i] == 0:
                        for j in range(ns):
                            if j == i or state[j] or S[j, SIDE] != S[i, SIDE] or pos[j] != pos[i]: continue
                            what = 0
                            if ew[i, X_SUITE] >= 0 and ew[j, X_SUITE] < 0: ew[j, X_SUITE] = ew[i, X_SUITE]; ew[i, X_SUITE] = -99; what += 1
                            if ew[i, X_ECM] >= 0 and ew[j, X_ECM] < 0: ew[j, X_ECM] = ew[i, X_ECM]; ew[j, X_LEVEL] = ew[i, X_LEVEL]; ew[i, X_ECM] = -99; what += 2
                            if rec and what:
                                L = note(log, ln, rnd, EV_LINK); L[2] = i; L[3] = j; L[4] = what
                for i in range(ns):
                    for j in range(i + 1, ns):
                        if state[i] or state[j] or S[i, SIDE] == S[j, SIDE] or pos[i] != pos[j]: continue
                        if rec:
                            L = note(log, ln, rnd, EV_DOGFIGHT)
                            L[2] = i; L[3] = j; L[4] = dog[i]; L[5] = off[i]; L[6] = dfn[i]; L[7] = off[j]; L[8] = dfn[j]
                            L[9] = dog_range(i, j, dog, off, dfn)

                # ---- ramming and boarding, at 0 km only
                taken = False
                for i in range(ns):
                    if state[i]: continue
                    order_ = plans[S[i, GROUP], sit[i], P_TOUCH]; t = target[i]
                    if hx[i, A_DOCK] == 0:
                        if order_ == KEEP_CLEAR or state[t] or hx[i, A_ENGINE] or hx[i, A_HELD] or pos[i] != pos[t] or dog_range(i, t, dog, off, dfn) > 0: continue
                        if order_ == RAM and dodges[i] > 0:
                            dodges[i] -= 1
                            ram(i, t, rnd, dfn, off, S, W, G, field, bp, dp_lost, dis, state, hx, mfx, first_dis, out, log, ln, tr)
                        elif order_ >= GRAPPLE_ON and hx[i, A_PARTY] and hx[t, A_HELD] == 0 and hx[t, A_DOCK] == 0:
                            out[i, O_DOCK] += grab(i, t, rnd, S, dis, fx, off, dfn, hx, log, ln, rec)
                        continue
                    t = hx[i, A_DOCK] - 1
                    if state[t]: continue
                    if board(i, t, rnd, S, G, hx, log, ln, tr, rec):
                        state[t] = boomed[t] = 1; taken = True
                explode(boomed, pos, 2, rnd, S, W, G, field, bp, dp_lost, dis, state, hx, mfx, first_dis, out, log, ln, tr)
                result = verdict(S, state)
                if result:
                    if taken: how = BY_BOARDING
                    break

                # ---- fire phase
                if resisted: let_go(rnd, W, pos, state, fx, mfx, log, ln, rec)
                for i in range(ns):                    # the sensor operator turns to missiles with any REA left
                    if state[i]: continue
                    for k in range(slots[0]):          # flares, at missiles that would go off next round
                        left = dodges[i] if S[i, SOLO] else ew[i, X_LEFT] // 5
                        if ms[k, 0] != i or not ms[k, 4] or 100 * ms[k, 2] < ms[k, 9] * plans[S[i, GROUP], sit[i], P_FLARE] or left <= 0 or flares[i] <= 0: continue
                        spend_rea(i, S, ew, dodges); flares[i] -= 1; out[i, O_FLARE] += 1
                        die = roll(); ease = eased(-dis[i] - fx[i, F_VIRUS] - 2 * fx[i, F_BLIND] - ew[i, X_JAMMED], S[i, SENS_LV]); m = die + S[i, SENS] + G[G_FLARE] + ease - 10
                        if m >= G[G_MTARGET]: ms[k, 0] = -1
                        if rec:
                            L = note(log, ln, rnd, EV_FLARE)
                            L[2] = i; L[3] = k; L[4] = die; L[5] = S[i, SENS]; L[6] = dis[i] + fx[i, F_VIRUS]; L[7] = ease; L[8] = m; L[9] = G[G_MTARGET]; L[10] = flares[i]
                            L[11] = ew[i, X_JAMMED]
                    if S[i, ECM] == 0: continue
                    for near in (1, 0):                # then ECM, at the missiles beside the ship before those on their way
                        for k in range(slots[0]):
                            left = dodges[i] if S[i, SOLO] else ew[i, X_LEFT] // 5
                            if ms[k, 0] != i or ms[k, 4] != near or left <= 0: continue
                            spend_rea(i, S, ew, dodges)
                            die = roll(); ease = eased(-dis[i] - fx[i, F_VIRUS] - 2 * fx[i, F_BLIND] - ew[i, X_JAMMED] + G[G_SOFT], S[i, SENS_LV]); m = die + S[i, SENS] + ease - 10
                            if m >= G[G_MTARGET]: ms[k, 0] = -1; out[i, O_SOFT] += 1
                            if rec:
                                L = note(log, ln, rnd, EV_SOFTKILL)
                                L[2] = i; L[3] = k; L[4] = die; L[5] = S[i, SENS]; L[6] = dis[i] + fx[i, F_VIRUS]; L[7] = ease; L[8] = m; L[9] = G[G_MTARGET]; L[10] = ew[i, X_JAMMED]

            for w in shooting:
                i = W[w, W_SHIP]
                if state[i]: continue
                enemy = -1                         # in an overrun, the ship it is passing
                if passing >= 0:
                    if passed[w] or W[w, W_LAUNCH] or W[w, W_PD] or ready_at[w] > rnd: continue
                    if i == passing:
                        for j in range(ns):
                            if enemy < 0 and state[j] == 0 and S[j, SIDE] != S[i, SIDE] and pos[j] == pos[i]: enemy = j
                    elif state[passing] == 0 and S[i, SIDE] != S[passing, SIDE] and pos[i] == pos[passing]: enemy = passing
                    if enemy < 0: continue
                    passed[w] = 1
                if passed[w] and enemy < 0:
                    if rec: note_hold(log, ln, rnd, i, w, -1, H_PASSED, 0, 0)
                    continue
                if ready_at[w] > rnd:
                    if rec:
                        note_hold(log, ln, rnd, i, w, -1, H_AMMO if ready_at[w] == 10**9 else H_RECHARGE, ready_at[w], 0)
                    continue
                effect = W[w, W_EFFECT]; weak = mfx[w, M_WEAK]
                if weak == 4 or (weak == 3 and W[w, W_LAUNCH]):
                    if rec: note_hold(log, ln, rnd, i, w, -1, H_DOWN, 0, 0)
                    continue
                if S[i, STRAIN] == 2 and boosted[i] == rnd:
                    if rec: note_hold(log, ln, rnd, i, w, -1, H_POWER, 0, 0)
                    continue
                strain = -2 if S[i, STRAIN] == 1 and boosted[i] == rnd and effect == 0 else 0      # the engines take power from the guns
                if mfx[w, M_DOWN] or (W[w, W_ENERGY] and hx[i, A_ENGINE]):
                    if rec: note_hold(log, ln, rnd, i, w, -1, H_DOWN, 2 if mfx[w, M_DOWN] else 1, 0)
                    continue
                p = plans[S[i, GROUP], sit[i]]
                t = enemy if enemy >= 0 else pick_target(w, i, rnd, S, W, state, pos, target, ready_at, ew, mfx)
                style = p[P_STYLE] if S[i, DARK] else 0
                if S[i, DARK] and enemy < 0 and (style == 2 or (style == 1 and not ew[i, X_DARK] and shown[i] >= rnd and fired_dark[i] != rnd)):      # hold fire, to go dark again
                    if rec: note_hold(log, ln, rnd, i, w, t, H_HIDE, 0, 0)
                    continue
                if W[w, W_DEPTH]:
                    t = target[i]; d = abs(pos[i] - pos[t])
                    if enemy < 0 and state[t] == 0 and unseen(i, t, ew) and d <= 6 and dcn < 64:
                        dc[dcn, 0] = pos[t]; dc[dcn, 1] = rnd + max(1, (d + 2) // 3); dcn += 1; out[i, O_CHARGE] += 1; used(w, rnd, W, ready_at, ammo)
                        if rec:
                            L = note(log, ln, rnd, EV_CHARGE); L[2] = i; L[3] = w; L[4] = t; L[5] = d; L[6] = dc[dcn - 1, 1]
                    elif rec: note_hold(log, ln, rnd, i, w, t, H_TARGET, 0, 0)
                    continue
                if W[w, W_BLOOM]:
                    t = target[i]
                    if enemy >= 0: continue
                    if state[t] or abs(pos[i] - pos[t]) > 3:
                        if rec: note_hold(log, ln, rnd, i, w, t, H_TARGET if state[t] else H_RANGE, abs(pos[i] - pos[t]), 3)
                        continue
                    a = 0
                    for j in range(ns):
                        if state[j] == 0 and pos[j] == pos[t]: a += 1 if S[j, SIDE] != S[i, SIDE] else -1
                    if a <= 0 and p[P_MIN] > -5:
                        if rec: note_hold(log, ln, rnd, i, w, t, H_CROWD, 0, 0)
                        continue
                    used(w, rnd, W, ready_at, ammo); out[i, O_SHOT] += 1; spot = pos[t]
                    if rec:
                        L = note(log, ln, rnd, EV_BLOOM); L[2] = i; L[3] = w; L[4] = t; L[5] = abs(pos[i] - spot)
                    if S[i, DARK]: give_away(i, rnd, ew, shown, fired_dark, log, ln, rec)
                    for k in range(slots[0]):
                        if ms[k, 0] < 0 or pos[ms[k, 0]] != spot: continue
                        die = np.random.randint(1, 7)
                        if die > 2: continue
                        ms[k, 0] = -1
                        if rec:
                            L = note(log, ln, rnd, EV_SWEPT); L[2] = k; L[3] = die
                    for j in range(ns):
                        if state[j] or pos[j] != spot or np.random.randint(1, 7) > 2: continue
                        out[i, O_HIT] += 1; d = damage_done(W[w, W_DMG], False, S[j, PEN], 0, tr)
                        if rec: note_damage(log, ln, rnd, i, j, w, W[w, W_DMG], 0, 0, S[j, PEN], 0, tr, d)
                        hurt(j, i, d, W[w, W_DMG], False, rnd, S, W, G, field, bp, dp_lost, dis, state, hx, mfx, first_dis, out, log, ln, tr)
                    continue
                if t >= 0 and enemy < 0 and unseen(i, t, ew): t = visible(claimed, i, w, S, W, state, pos, ew)
                if effect == R_TRACTOR and enemy < 0:          # it stays on the ship it holds
                    for j in range(ns):
                        if fx[j, F_BY] == w + 1 and state[j] == 0: t = j
                if effect == R_HARPOON and t >= 0 and fx[t, F_GRIP] > 0:
                    if rec: note_hold(log, ln, rnd, i, w, t, H_HELD, 0, 0)
                    continue
                if W[w, W_LAUNCH]:
                    d = 0 if t < 0 else abs(pos[i] - pos[t]); when = p[P_LAUNCH]; reach = launch_range(w, W, G)
                    if t >= 0 and barred(claimed, i, t, w, S, W): t = -1 if enemy >= 0 else another(claimed, i, w, S, W, state, pos)
                    if t < 0 or d > reach:
                        if rec: note_hold(log, ln, rnd, i, w, t, H_TARGET if t < 0 else H_RANGE, d, reach)
                        continue
                    slow = W[w, W_LAUNCH] != TUBE_FAST; fast = W[w, W_LAUNCH] != TUBE_SLOW      # what this tube can fire
                    if W[w, W_SALVO] == 0 and slow * (ammo_m[i] + ammo_p[i]) + fast * ammo_r[i] <= 0:
                        ready_at[w] = 10**9                # out of ammunition
                        if rec: note_hold(log, ln, rnd, i, w, t, H_AMMO, 0, 0)
                        continue
                    if when == HOLD or (when == CLOSE and d > 1):
                        if rec: note_hold(log, ln, rnd, i, w, t, H_SAVE, d, 0)
                        continue
                    if d > 0 and ew[t, X_HIDE] and ew[i, X_SENS] < G[G_LOCK]:
                        if rec: note_hold(log, ln, rnd, i, w, t, H_LOCK, ew[i, X_SENS], G[G_LOCK])
                        continue
                    if S[i, SOLO]:
                        if dodges[i] <= 0:
                            if rec: note_hold(log, ln, rnd, i, w, t, H_REA, 0, 0)
                            continue
                        dodges[i] -= 1; fired[i] = 1
                    # locking on is a roll to hit at -1 for every 10,000 km. The target's Defense does not matter, but its ECM does
                    claimed[i, t] = W[w, W_BAT] + 1
                    far_off = -(d // 10); jinx = -int(mfx[w, M_JINX] + mfx[w, M_BRIEF] > 0); blur = -fx[i, F_BLIND] if d > 0 else 0
                    jam = ecm_on(i, t, S, ew); aim = 2 if W[w, W_REA] >= 10 and not S[i, SOLO] else 0; ease = eased(far_off - dis[i] - fx[i, F_VIRUS] + jinx + blur + jam, W[w, W_GUN_LV])
                    die = roll(); m = die + W[w, W_GUN] + ease + aim - 10
                    if rec:
                        L = note(log, ln, rnd, EV_LOCK)
                        L[2] = i; L[3] = t; L[4] = w; L[5] = d; L[6] = W[w, W_GUN]; L[7] = far_off; L[8] = dis[i] + fx[i, F_VIRUS]; L[9] = jinx; L[10] = blur; L[11] = jam
                        L[12] = ease; L[13] = aim; L[14] = die; L[15] = m
                    if S[i, DARK]: give_away(i, rnd, ew, shown, fired_dark, log, ln, rec)
                    if m < 0: continue                     # it keeps the missile for another try
                    if W[w, W_SALVO]:                      # everything in a pack leaves at once
                        used(w, rnd, W, ready_at, ammo)
                        for _ in range(W[w, W_SALVO]):
                            for k in range(MM):
                                if ms[k, 0] >= 0: continue
                                ms[k, 0] = t; ms[k, 1] = d; ms[k, 2] = W[w, W_DMG]; ms[k, 3] = G[G_MFUEL]; ms[k, 4] = 0; ms[k, 6] = i; ms[k, 7] = W[w, W_DMG] // 10; ms[k, 8] = 0
                                ms[k, 9] = max(1, W[w, W_DMG] // (50 if W[w, W_HEAVY] else 5))      # so orders about which missiles are worth a shot see a missile or a rocket
                                ms[k, 12] = W[w, W_BURN]; ms[k, 10] = W[w, W_SPEED]; ms[k, 11] = W[w, W_MPEN]; slots[0] = max(slots[0], k + 1); out[i, O_LAUNCH] += 1
                                if rec:
                                    L = note(log, ln, rnd, EV_LAUNCH); L[2] = i; L[3] = t; L[4] = w; L[5] = ms[k, 2]; L[6] = k; L[7] = d; L[8] = ammo[w]; L[9] = 0
                                break
                        continue
                    para = slow and ammo_p[i] > 0          # parasites go first, to soften the target
                    big = slow and ammo_m[i] > 0 and (when != ROCKETS_FIRST or not fast or ammo_r[i] <= 0)
                    if para: ammo_p[i] -= 1; big = True
                    elif big: ammo_m[i] -= 1
                    else: ammo_r[i] -= 1; out[i, O_ROCKET] += 1
                    slot = -1
                    for k in range(ms.shape[0]):
                        if ms[k, 0] < 0:
                            slot = k
                            ms[k, 0] = t; ms[k, 1] = d; ms[k, 9] = W[w, W_DMG]; ms[k, 12] = 0; ms[k, 10] = G[G_MSPEED] if big else G[G_RSPEED]; ms[k, 11] = G[G_MPEN] if big else G[G_RPEN]
                            ms[k, 2] = (G[G_MDMG] if big else G[G_RDMG]) * ms[k, 9] // 100; ms[k, 7] = (G[G_MBLAST] if big else G[G_RBLAST]) * ms[k, 9] // 100
                            ms[k, 3] = G[G_MFUEL]; ms[k, 4] = 0; ms[k, 6] = i; ms[k, 8] = (W[w, W_INT] or G[G_PARASITE]) if para else 0; slots[0] = max(slots[0], k + 1)
                            break
                    out[i, O_LAUNCH] += 1
                    if rec:
                        L = note(log, ln, rnd, EV_LAUNCH)
                        L[2] = i; L[3] = t; L[4] = w; L[5] = (W[w, W_INT] or G[G_PARASITE]) if para else (G[G_MDMG] if big else G[G_RDMG]) * W[w, W_DMG] // 100; L[6] = slot; L[7] = d; L[8] = ammo_m[i] + ammo_r[i] + ammo_p[i]; L[9] = para
                    continue
                solo = S[i, SOLO] > 0                      # a pilot flying alone has one pool of REA for shots and dodges
                rea = dodges[i] * 5 if solo else W[w, W_REA]; shots = 0; aimed = False
                why = H_REA; best = 0; floor = 0; turret = W[w, W_PD] > 0; each = 3 if turret else 5
                worth = min(1000, p[P_PD]) if turret else p[P_PD]      # a turret has nothing better to shoot at
                jammed = False
                while shots < W[w, W_ROF] and rea >= each and state[i] == 0 and not jammed:
                    # incoming missiles first, if there is a fair chance
                    k = -1
                    for q in range(slots[0] if enemy < 0 and effect == 0 else 0):
                        if (ms[q, 0] == i or (S[i, FIGHTER] and ms[q, 0] >= 0 and S[ms[q, 0], SIDE] == S[i, SIDE] and pos[ms[q, 0]] == pos[i])) and 100 * ms[q, 2] >= ms[q, 9] * worth and (k < 0 or ms[q, 1] < ms[k, 1]): k = q
                    if k >= 0:
                        km = ms[k, 1] * 1000 if ms[k, 1] > 0 else ms[k, 5] * 100
                        jinx = -int(mfx[w, M_JINX] + mfx[w, M_BRIEF] > 0)
                        ease = eased(-(km // W[w, W_KM]) - dis[i] - fx[i, F_VIRUS] + jinx, W[w, W_GUN_LV])
                        seen = radar(i, S, state, pos, ew); mod = W[w, W_GUN] + ease + off[i] + ms[k, 11] + W[w, W_PD] + seen + strain
                        if mod >= 0:
                            rea -= each; shots += 1; die = roll(); good = die + mod >= 10; jammed = die < W[w, W_SEIZE]
                            if good: ms[k, 0] = -1
                            if rec:
                                L = note(log, ln, rnd, EV_INTERCEPT)
                                L[2] = i; L[3] = k; L[4] = w; L[5] = km; L[6] = W[w, W_GUN]; L[7] = off[i]; L[8] = -(km // W[w, W_KM])
                                L[9] = dis[i] + fx[i, F_VIRUS]; L[10] = ease; L[11] = ms[k, 11] + W[w, W_PD]; L[12] = die; L[13] = die + mod - 10; L[14] = jinx; L[15] = seen; L[16] = strain
                            used(w, rnd, W, ready_at, ammo)
                            if jammed: seize(w, i, die, rnd, W, ready_at, log, ln, rec)
                            if ready_at[w] == 10**9: break
                            continue
                    if turret:
                        t = -1; why = H_TARGET; break
                    if t >= 0 and state[t] and enemy >= 0: break
                    if t >= 0 and state[t]: t = pick_target(w, i, rnd, S, W, state, pos, target, ready_at, ew, mfx)
                    if t >= 0 and barred(claimed, i, t, w, S, W): t = -1 if enemy >= 0 else another(claimed, i, w, S, W, state, pos)
                    if t >= 0 and enemy < 0 and unseen(i, t, ew): t = visible(claimed, i, w, S, W, state, pos, ew)
                    if t < 0:
                        why = H_TARGET; break
                    part = p[P_PART] == AT_PART and effect == 0 and S[t, EXPOSE] > 0 and not hx[t, A_PART_OUT]
                    mod = to_hit(w, i, t, S, W, G, pos, dog, off, dfn, dis, ew, fx, mfx, tr, G[G_CALLED] if part else 0) + strain
                    if W[w, W_REACH] and tr[0] > W[w, W_REACH]:
                        why = H_REACH; best = tr[0]; floor = W[w, W_REACH]; break
                    seen = radar(i, S, state, pos, ew) if S[t, FIGHTER] else 0; mod += seen
                    spread = W[w, W_SPREAD] > 0 and mod <= p[P_SPREAD]
                    if spread: mod += 3
                    aim = 0
                    if not spread and not aimed and (W[w, W_ROF] - shots == 1 or p[P_GUN] == AIM or rea < 10):
                        aim = 3 if rea >= 13 else 2 if rea >= 10 else 1 if rea >= 8 else 0
                    floor = max(-10, p[P_MIN] if W[w, W_COOL] or W[w, W_AMMO] else -10)
                    if mod + aim < floor:
                        why = H_POOR; best = mod + aim; break
                    if aim: rea -= (0, 3, 5, 8)[aim]; aimed = True
                    if S[i, DARK]: give_away(i, rnd, ew, shown, fired_dark, log, ln, rec)
                    rea -= 5; shots += 1; out[i, O_SHOT] += 1; claimed[i, t] = W[w, W_BAT] + 1
                    used(w, rnd, W, ready_at, ammo)
                    dodging = dodges[t] > 0 and mod + aim >= -2
                    if S[t, SOLO] and not fired[t] and plans[S[t, GROUP], sit[t], P_SOLO] == FIRE_FIRST: dodging = False
                    if effect == R_TARGETING or effect == R_SYSTEMS: dodging = False      # nobody dodges a signal
                    use = min(10, charge[i]) if W[w, W_ENERGY] and effect == 0 else 0; charge[i] -= use      # the grid feeds one shot at a time
                    extra = lent[i]; lent[i] = 0          # anything the captain lent goes on the first shot
                    die = roll(); m = die + mod + aim + extra - 10
                    jammed = die < W[w, W_SEIZE]
                    if rec:
                        L = note(log, ln, rnd, EV_SHOT)
                        L[2] = i; L[3] = t; L[4] = w; L[5] = tr[0]; L[6] = W[w, W_GUN]; L[7] = W[w, W_BONUS]; L[8] = off[i]; L[9] = dfn[t]
                        L[10] = tr[1]; L[11] = tr[2]; L[12] = dis[i] + fx[i, F_VIRUS]; L[13] = tr[3]; L[14] = tr[4]; L[15] = aim; L[16] = die; L[17] = m; L[18] = extra; L[19] = tr[5]; L[20] = tr[6]; L[21] = tr[7]; L[22] = use; L[23] = G[G_CALLED] if part else 0; L[24] = G[G_CLOSING]; L[25] = seen; L[26] = 3 if spread else 0; L[27] = tr[8]; L[28] = strain
                    if jammed: seize(w, i, die, rnd, W, ready_at, log, ln, rec)
                    if m >= 0 and ew[t, X_DECOY] > 0 and ew[i, X_SENS] < ew[t, X_DECOY] - 1:      # 1d6 before any dodge: the hit may destroy the decoy instead
                        die = np.random.randint(1, 7); fooled = die <= G[G_DECOY]
                        if rec:
                            L = note(log, ln, rnd, EV_DECOYED); L[2] = t; L[3] = i; L[4] = w; L[5] = fooled; L[6] = die
                        if fooled: ew[t, X_DECOY] = 0; m = -1; dodging = False
                    if dodging:
                        dodges[t] -= 1
                        die = roll(); ease = eased(-dis[t] - fx[t, F_VIRUS], S[t, PILOT_LV])
                        dm = die + S[t, PILOT] + ease - 10 + W[w, W_GLOW]
                        if rec:
                            L = note(log, ln, rnd, EV_DODGE)
                            L[2] = t; L[3] = i; L[4] = die; L[5] = S[t, PILOT]; L[6] = dis[t] + fx[t, F_VIRUS]; L[7] = ease; L[8] = dm; L[9] = m
                            L[10] = m >= 0 and dm >= m; L[11] = dodges[t]; L[12] = W[w, W_GLOW]
                        if m >= 0 and dm >= m: m = -1
                    if m >= 0 and pool[t] > 0 and effect == 0:       # a fighter pilot spends the Evasion pool
                        had = m
                        if pool[t] > m: pool[t] -= m + 1; m = -1
                        elif m >= 6 and m - pool[t] < 6: pool[t] -= m - 5; m = 5
                        if rec and m != had:
                            L = note(log, ln, rnd, EV_EVADE); L[2] = t; L[3] = i; L[4] = had; L[5] = m; L[6] = pool[t]
                    if m < 0:
                        if ready_at[w] == 10**9: break
                        continue
                    out[i, O_HIT] += 1
                    if effect:
                        strike(i, t, w, effect, W[w, W_INT] * (4 - weak) // 4, rnd, S, W, G, bp, dis, state, fx, mfx, first_dis, out, log, ln, tr, rec)
                        if ready_at[w] == 10**9: break
                        continue
                    base = W[w, W_DMG] * (4 - weak) // 4
                    base = base * (10 + use) // 10
                    if spread: base = base * W[w, W_SPREAD] // 100
                    guard = (S[t, EXP_PEN] if part else S[t, PEN]) + field[t]
                    d = damage_done(base, W[w, W_PEN] == 1, guard, m, tr)
                    if rec:
                        note_damage(log, ln, rnd, i, t, w, W[w, W_DMG] * (4 - weak) // 4 * (W[w, W_SPREAD] if spread else 100) // 100, use, W[w, W_PEN], guard, m, tr, d)
                    before = dp_lost[t] - bp[t]; shield = field[t]
                    if part: hit_part(t, i, w, d, base, rnd, S, W, G, field, bp, dp_lost, dis, state, hx, mfx, first_dis, out, log, ln, tr)
                    else: hurt(t, i, d, base, False, rnd, S, W, G, field, bp, dp_lost, dis, state, hx, mfx, first_dis, out, log, ln, tr)
                    if W[w, W_STRIP] and field[t]:
                        more = min(field[t], (shield - field[t]) * W[w, W_STRIP] // 100); field[t] -= more
                        if rec and more:
                            L = note(log, ln, rnd, EV_STRIPPED); L[2] = t; L[3] = i; L[4] = w; L[5] = more; L[6] = field[t]
                    if hx[i, A_DOCK] == t + 1 and not hx[i, A_BREACH] and dp_lost[t] - bp[t] - before >= 100:
                        hx[i, A_BREACH] = 1            # a hole big enough to board through
                        if rec:
                            L = note(log, ln, rnd, EV_BREACH); L[2] = i; L[3] = t; L[4] = w; L[5] = -1; L[6] = dp_lost[t] - bp[t] - before; L[8] = 1
                    if ready_at[w] == 10**9: break         # that was its last shot for now
                if solo: dodges[i] = rea // 5
                fired[i] = 1
                if shots == 0: note_hold(log, ln, rnd, i, w, t, why, best, floor)
            explode(boomed, pos, 3, rnd, S, W, G, field, bp, dp_lost, dis, state, hx, mfx, first_dis, out, log, ln, tr)
            result = verdict(S, state)
            if passing < 0 or result: break
            retarget(S, state, pos, target)
        if result: break
        if G[G_GIVE_UP]:
            for side in range(2):
                left, of = beaten(side, S, state, G)
                if of == 0: continue
                result = 2 - side if result == 0 else 3        # both at once is nobody's win
                how = BY_GIVING_UP if result < 3 else 0
                if rec:
                    L = note(log, ln, rnd, EV_GAVEUP); L[2] = side; L[3] = left; L[4] = of
            if result: break
        retarget(S, state, pos, target)
    if rec:
        note_states(log, ln, rnd, pos, dp_lost, bp, field, dis, state, far, ammo_m, ammo_r, nitro, fly, burn, run, decoys, ew, W, fx, mfx, hx, fuel)
    for i in range(ns):
        if state[i] == 2 and S[i, SIDE] == result - 1 and how != BY_GIVING_UP: how = BY_ESCAPE
        out[i, O_SURV] += state[i] != 1
        out[i, O_ESC] += state[i] == 2
        out[i, O_TAKEN] += dp_lost[i]
        out[i, O_BLOWN] += hx[i, A_BLOWN]; out[i, O_PART] += hx[i, A_PART_OUT]
        out[i, O_NEAR] += touched[i]; out[i, O_RAN] += run[i]
        out[i, O_PUSH] += burns[i] > G[G_BURN_LIMIT] + S[i, EXTRA_FUEL]; out[i, O_DRY] += fuel[i] <= 0
        if first_dis[i]:
            out[i, O_DR] += first_dis[i]; out[i, O_DN] += 1
    return result, rnd, ln[0], how


@njit(cache=True)
def note_missile(log, ln, r, k, t, ms, result, off, dfn):
    L = note(log, ln, r, EV_MISSILE)
    L[2] = k; L[3] = t; L[4] = ms[k, 1]; L[5] = ms[k, 3]; L[6] = result; L[7] = ms[k, 6]; L[8] = off; L[9] = dfn


@njit(cache=True)
def note_assistant(log, ln, r, i, S, die, ease, m, order, mended, dis):
    L = note(log, ln, r, EV_ASSISTANT)
    L[2] = i; L[3] = die; L[4] = S[i, ASST]; L[5] = ease; L[6] = m; L[7] = order; L[8] = mended; L[9] = dis


@njit(cache=True)
def note_hold(log, ln, r, i, w, t, reason, value, need):
    L = note(log, ln, r, EV_HOLD)
    L[2] = i; L[3] = w; L[4] = t; L[5] = reason; L[6] = value; L[7] = need


@njit(cache=True)
def note_damage(log, ln, r, i, t, w, base, charge, pen, pen_def, margin, tr, total):
    L = note(log, ln, r, EV_DAMAGE)
    L[2] = i; L[3] = t; L[4] = w; L[5] = base; L[6] = charge; L[7] = pen; L[8] = pen_def; L[9] = tr[1]; L[10] = tr[2]
    L[11] = margin; L[12] = tr[3]; L[13] = tr[0]; L[14] = tr[4]; L[15] = total


@njit(cache=True)
def retarget(S, state, pos, target):
    for i in range(S.shape[0]):
        if state[i] == 0 and state[target[i]]:
            bd = 10**9
            for j in range(S.shape[0]):
                if state[j] == 0 and S[j, SIDE] != S[i, SIDE] and abs(pos[i] - pos[j]) < bd:
                    bd = abs(pos[i] - pos[j]); target[i] = j


@njit(cache=True)
def verdict(S, state):
    """A side wins by crippling every enemy, or by getting its escaping ships away."""
    alive0 = alive1 = 0
    for i in range(S.shape[0]):
        if state[i] != 1:
            if S[i, SIDE] == 0: alive0 += 1
            else: alive1 += 1
    if alive0 == 0 and alive1 == 0: return 4
    if alive1 == 0: return 1
    if alive0 == 0: return 2
    for side in range(2):
        runners = 0; away = 0; left = 0
        for i in range(S.shape[0]):
            if S[i, SIDE] == side and S[i, GOAL] == ESCAPE:
                runners += 1; away += state[i] == 2; left += state[i] == 0
        if runners and left == 0:
            return 1 + side if 2 * away >= runners else 2 - side
    for side in range(2):                      # everyone left on this side broke off and got away
        left = 0
        for i in range(S.shape[0]):
            if S[i, SIDE] == side and state[i] == 0: left += 1
        if left == 0: return 3
    return 0


@njit(cache=True)
def beaten(side, S, state, G):
    """How many ships a fleet that gives up has left, and how many it had; 0 and 0 for a side that fights on."""
    left = of = 0
    for i in range(S.shape[0]):
        if S[i, SIDE] != side: continue
        if S[i, GOAL] == ESCAPE or S[i, STATION]: return 0, 0      # already getting away, or nowhere to go
        of += 1; left += state[i] == 0
    return (left, of) if of >= G[G_GIVE_UP] and 2 * left < of else (0, 0)


@njit(cache=True)
def dog_range(i, j, dog, off, dfn):
    """Kilometers / 100 between two ships in the same tick: the shorter of the two readings."""
    r = dog[min(i, j)]
    a = min(r - off[i] + dfn[j], r - off[j] + dfn[i])
    return max(0, min(9, a))


@njit(cache=True)
def range_penalty(w, i, km, S, W, ew):
    pen = -(km // W[w, W_KM])
    if ew[i, X_SUITE] >= 0: pen = min(0, pen + S[i, SENS_LV])
    if W[w, W_FALL] and km // 1000 > W[w, W_FALL]: pen -= 4 * (km // 1000 - W[w, W_FALL])
    return pen


@njit(cache=True)
def ecm_on(i, t, S, ew):
    """What ship t's ECM takes off ship i's aim: nothing if i's sensor roll was as good."""
    return -ew[t, X_LEVEL] if ew[t, X_ECM] >= 0 and ew[i, X_SENS] < ew[t, X_ECM] else 0


@njit(cache=True)
def unseen(j, i, ew):
    """Whether ship j cannot make out ship i, which has gone dark."""
    return ew[i, X_DARK] > 0 and ew[j, X_SENS] < ew[i, X_DARK] - 1


@njit(cache=True)
def give_away(i, rnd, ew, shown, fired_dark, log, ln, rec):
    """Firing lights up a ship with Deep Stealth, this round and the next."""
    if rec and ew[i, X_DARK]:
        L = note(log, ln, rnd, EV_SHOWN); L[2] = i; L[3] = BY_FIRING
    ew[i, X_DARK] = 0; shown[i] = rnd + 1; fired_dark[i] = rnd


@njit(cache=True)
def visible(claimed, i, w, S, W, state, pos, ew):
    """The nearest enemy that ship i can see and this gun may fire at, or -1."""
    t = -1
    for j in range(S.shape[0]):
        if state[j] == 0 and S[j, SIDE] != S[i, SIDE] and not unseen(i, j, ew) and not barred(claimed, i, j, w, S, W) and (t < 0 or abs(pos[i] - pos[j]) < abs(pos[i] - pos[t])): t = j
    return t


@njit(cache=True)
def radar(i, S, state, pos, ew):
    """The best defense radar working for ship i: its own, or a friend's in the same tick."""
    b = 0
    for j in range(S.shape[0]):
        if state[j] == 0 and S[j, SIDE] == S[i, SIDE] and pos[j] == pos[i]: b = max(b, ew[j, X_RADAR])
    return b


@njit(cache=True)
def to_hit(w, i, t, S, W, G, pos, dog, off, dfn, dis, ew, fx, mfx, tr, called=0):
    """To-hit modifier. `called` is the penalty for aiming at a part of the ship. `tr` keeps the working: km, bare range penalty, points the sensor suite
    took off it, every penalty together after the gunner's level is counted, the ECM penalty, the stealth penalty,
    what a targeting virus takes off, what hurt sensors take off beyond the same tick, and what the target's leaky engines give back."""
    km = abs(pos[i] - pos[t]) * 1000
    if km == 0: km = dog_range(i, t, dog, off, dfn) * 100
    pen = range_penalty(w, i, km, S, W, ew)
    tr[8] = min(-pen, S[t, LEAK] * (2 if ew[i, X_SUITE] >= 0 else 1)) if km >= 1000 else 0; pen += tr[8]
    tr[6] = -int(mfx[w, M_JINX] + mfx[w, M_BRIEF] > 0); tr[7] = -fx[i, F_BLIND] if km >= 1000 else 0
    jam = ecm_on(i, t, S, ew)
    if S[i, OLD]: jam *= 2
    hide = ew[t, X_HIDE] * (2 if S[i, OLD] else 1) if km >= 1000 and ew[i, X_SENS] < G[G_LOCK] else 0
    ease = eased(pen - dis[i] - fx[i, F_VIRUS] + tr[6] + tr[7] - dfn[t] + jam + hide + called, W[w, W_GUN_LV])      # the gunner's level eases them all
    tr[0] = km; tr[1] = -(km // W[w, W_KM]); tr[2] = pen - tr[1] - tr[8]; tr[3] = ease; tr[4] = jam; tr[5] = hide
    return W[w, W_GUN] + W[w, W_BONUS] + off[i] + ease + G[G_CLOSING]


@njit(cache=True)
def launch_range(w, W, G):
    """How far a launcher reaches, in ticks. One that carries its own missiles has its own range."""
    return W[w, W_REACH] // 1000 if W[w, W_SALVO] and W[w, W_REACH] else G[G_MRANGE]


@njit(cache=True)
def barred(claimed, i, t, w, S, W):
    """Whether another of ship i's batteries has already fired at ship t this round. Stations are big enough for several."""
    return S[t, STATION] == 0 and claimed[i, t] > 0 and claimed[i, t] != W[w, W_BAT] + 1


@njit(cache=True)
def another(claimed, i, w, S, W, state, pos):
    """The nearest enemy that none of ship i's other batteries has fired at this round, or -1."""
    t = -1
    for j in range(S.shape[0]):
        if state[j] == 0 and S[j, SIDE] != S[i, SIDE] and not barred(claimed, i, j, w, S, W) and (t < 0 or abs(pos[i] - pos[j]) < abs(pos[i] - pos[t])): t = j
    return t


@njit(cache=True)
def useful(w, i, t, rnd, S, W, pos, ready_at, ew, mfx):
    if ready_at[w] > rnd or W[w, W_PD] or mfx[w, M_DOWN]: return False
    d = abs(pos[i] - pos[t])
    if W[w, W_LAUNCH]: return d <= (W[w, W_REACH] // 1000 if W[w, W_SALVO] and W[w, W_REACH] else 4)
    km = d * 1000 if d else 200
    if W[w, W_REACH] and km > W[w, W_REACH]: return False
    return W[w, W_GUN] + W[w, W_BONUS] + min(0, range_penalty(w, i, km, S, W, ew) + (S[t, LEAK] if d else 0)) >= -4


@njit(cache=True)
def pick_target(w, i, rnd, S, W, state, pos, target, ready_at, ew, mfx):
    """Each battery takes its own enemy. A battery passes its enemy on when none of its guns can use the shot."""
    enemies = 0
    rank = 0                                   # batteries ahead of mine that have a use for a target
    t = target[i]
    b = W[w, W_BAT]
    if state[t]: return -1
    if S[t, STATION] == 2 or (S[t, STATION] == 1 and b < 3): return t      # big enough for several batteries at once
    for q in range(b):
        for v in range(W.shape[0]):
            if W[v, W_SHIP] == i and W[v, W_BAT] == q and (useful(v, i, t, rnd, S, W, pos, ready_at, ew, mfx) or ready_at[v] == rnd + 1 + W[v, W_COOL]):
                rank += 1
                break
    if rank == 0: return t
    # nearest enemies after the main target
    seen = 0
    for d in range(200):
        for j in range(S.shape[0]):
            if j != t and state[j] == 0 and S[j, SIDE] != S[i, SIDE] and abs(pos[i] - pos[j]) == d:
                seen += 1
                if seen == rank: return j
    return -1


@njit(cache=True)
def wound_crew(t, first, last, penalty, cause, die, need, margin, S, W, hx, mfx, w, rnd, log, ln):
    """One of the crew is wounded, and takes this off every roll. Only the worst wound counts. Posts `first` to `last` are changed
    together, or the gunner of gun w if it is 0 or more."""
    if w >= 0:
        W[w, W_GUN] -= max(0, penalty - mfx[w, M_HURT]); mfx[w, M_HURT] = max(penalty, mfx[w, M_HURT])
    for k in range(first, last):
        S[t, POSTS[k]] -= max(0, penalty - hx[t, A_WOUND + k]); hx[t, A_WOUND + k] = max(penalty, hx[t, A_WOUND + k])
    L = note(log, ln, rnd, EV_WOUNDED)
    L[2] = t; L[3] = first if w < 0 else 5; L[4] = w; L[5] = die; L[6] = need; L[7] = margin; L[8] = penalty; L[9] = cause


@njit(cache=True)
def crew_hit(t, intensity, S, W, hx, mfx, rnd, log, ln):
    """Everyone rolls against CON 12. In a hit on the crew, failing is a Major Wound (-4) and making it by less than 3 a Minor one (-2).
    Radiation makes the roll harder by 1 for every 10 points of Intensity: -2, -4, or -8 for a Critical failure or worse."""
    for k in range(5 + W.shape[0]):
        w = k - 5
        if w >= 0 and W[w, W_SHIP] != t: continue
        if (k == 1 and S[t, ENG_LV] == 0) or (k == 3 and S[t, CAPT_LV] == 0) or (k == 4 and S[t, ASST_LV] == 0) or (S[t, SOLO] and k > 0): continue
        if S[t, DECKS] and np.random.randint(0, 10) >= 3: continue      # on another deck
        die = roll(); m = die + 2 - intensity // 10 - 10
        if intensity: loss = 0 if m >= 0 else 2 if m >= -3 else 4 if m >= -6 else 8
        else: loss = 4 if m < 0 else 2 if m < 3 else 0
        if loss: wound_crew(t, k, k + 1 if w < 0 else k, loss, intensity, die, 10, m, S, W, hx, mfx, w, rnd, log, ln)
        if loss and S[t, SOLO]:                # the same person does everything
            wound_crew(t, 2, 3, loss, intensity, die, 10, m, S, W, hx, mfx, -1, rnd, log, ln)
            for v in range(W.shape[0]):
                if W[v, W_SHIP] == t: wound_crew(t, 0, 0, loss, intensity, die, 10, m, S, W, hx, mfx, v, rnd, log, ln)


@njit(cache=True)
def shut_down(t, system, points, W, hx, mfx):
    """Takes a system out until the engineer has put `points` into it, or for good. Returns a gun it struck, or -1."""
    struck = -1
    if system == Y_ENGINE: hx[t, A_ENGINE] = max(hx[t, A_ENGINE], points)
    elif system == Y_SENSORS:
        blur = 4 + np.random.randint(1, 7); more = max(0, blur - hx[t, A_BLUR]); hx[t, A_BLUR] += more
        hx[t, A_SENSORS] = max(hx[t, A_SENSORS], points)
        for w in range(W.shape[0]):
            if W[w, W_SHIP] == t: W[w, W_GUN] -= more
    else:                                      # the battery of its strongest working gun
        for w in range(W.shape[0]):
            if W[w, W_SHIP] == t and mfx[w, M_DOWN] == 0 and (struck < 0 or W[w, W_DMG] * W[w, W_ROF] > W[struck, W_DMG] * W[struck, W_ROF]): struck = w
        if struck >= 0:
            several = False
            for w in range(W.shape[0]): several |= W[w, W_SHIP] == t and W[w, W_BAT] != W[struck, W_BAT]
            for w in range(W.shape[0]):
                if W[w, W_SHIP] == t and (w == struck or (several and W[w, W_BAT] == W[struck, W_BAT])): mfx[w, M_DOWN] = max(mfx[w, M_DOWN], 2 if points == GONE else 1)
            if points < GONE: hx[t, A_GUNS] += points
    return struck


@njit(cache=True)
def failure(t, src, x, base, rnd, S, W, G, state, hx, mfx, out, log, ln):
    """The captain takes a System Failure roll in place of x disruption: 1d10, -4 to -8 by how bad the hit was, on the book's table (p. 23).
    Returns True if the hit's damage is to be applied again."""
    out[t, O_GAMBLE] += 1
    mod = -4 if x < 16 else -5 if x < 20 else -6 if x < 28 else -7 if x < 56 else -8
    die = np.random.randint(1, 11); number = die + mod; again = False; struck = -1; left = 0; detail = 0; extra = 0
    system = Y_BLOWN if number <= 0 else Y_LIFE if number >= 7 else number      # 7 or more is the target's choice, and life support has 100 hours of battery
    if system == Y_CREW:
        detail = np.random.randint(1, 7); cargo = detail > 3
        if hx[t, A_CREW] and hx[t, A_CARGO]: cargo = False; again = True
        elif hx[t, A_CREW]: cargo = True
        elif hx[t, A_CARGO]: cargo = False
        if cargo: system = Y_CARGO if S[t, CARGO] > 0 else Y_HULL
    if system == Y_ENGINE:
        hx[t, A_ENGINE_HITS] += 1; left = 30 if hx[t, A_ENGINE_HITS] == 1 else GONE
        if hx[t, A_ENGINE_HITS] >= 3: system = Y_BLOWN
        else: shut_down(t, Y_ENGINE, left, W, hx, mfx)
    if system == Y_BLOWN:                     # the firing captain chooses to leave a wreck, unless the settings say to blow it up. A fire always blows it up
        state[t] = 1; hx[t, A_BLOWN] = src < 0 or (G[G_BLOW_UP] and S[src, GOAL] != BOARD); detail = hx[t, A_BLOWN]
    elif system == Y_CREW: hx[t, A_CREW] = 1
    elif system == Y_CARGO: hx[t, A_CARGO] = 1
    elif system == Y_GUNS: left = 15; struck = shut_down(t, Y_GUNS, left, W, hx, mfx)
    elif system == Y_SENSORS: left = 30; shut_down(t, Y_SENSORS, left, W, hx, mfx); detail = hx[t, A_BLUR]
    crew = system == Y_CREW
    if system == Y_HULL or again:             # every maneuver limit falls to -1. Another hull hit may do its damage twice
        extra = hx[t, A_HULL]; hx[t, A_HULL] += 1; again = extra > 0 and np.random.randint(1, 7) <= 2
        S[t, MOVE] = S[t, OFF] = S[t, DEF] = -1
    hazard = 0; hdie = 0; amount = 0
    if state[t] == 0 and system != Y_LIFE:
        hdie = np.random.randint(1, 7)
        if hdie + mod - extra < 0:
            hazard = 1 + np.random.randint(0, 2)      # fire or radiation, evenly
            if hazard == 1: amount = base // 4; hx[t, A_FIRE] += amount; hx[t, A_LIT] = src; out[t, O_FIRE] += amount > 0
            else: amount = 30 + 10 * np.random.randint(1, 7)
    L = note(log, ln, rnd, EV_FAILURE)
    L[2] = t; L[3] = die; L[4] = mod; L[5] = number; L[6] = system; L[7] = struck; L[8] = detail; L[9] = left; L[10] = hdie; L[11] = hazard; L[12] = mod - extra
    L[13] = amount; L[14] = state[t]
    if crew: crew_hit(t, 0, S, W, hx, mfx, rnd, log, ln)
    if hazard == 2: crew_hit(t, amount, S, W, hx, mfx, rnd, log, ln)
    return again


@njit(cache=True)
def suffer(t, src, x, base, rnd, S, W, G, dis, state, hx, mfx, first_dis, out, log, ln):
    """A hit causes x disruption, or a System Failure roll if the captain would rather. `hurt` has already logged which."""
    if x and first_dis[t] == 0: first_dis[t] = rnd
    if gambles(t, x, hx): return failure(t, src, x, base, rnd, S, W, G, state, hx, mfx, out, log, ln)
    dis[t] += x
    if finished(x, dis[t], G): state[t] = 1
    elif x >= 16 and hx[t, A_LASTING] == 0:
        mod = -5 if x < 20 else -8 if x < 28 else -11 if x < 56 else -14
        die = roll(); ease = eased(mod, S[t, ENG_LV]); m = die + S[t, ENG] + ease - 10
        if m < 0 or S[t, ENG_LV] == 0: hx[t, A_LASTING] = 8
        L = note(log, ln, rnd, EV_LASTING); L[2] = t; L[3] = die; L[4] = S[t, ENG]; L[5] = ease; L[6] = mod; L[7] = m; L[8] = hx[t, A_LASTING]
    return False


@njit(cache=True)
def finished(x, total, G):
    """Whether x disruption from one hit, which makes `total`, puts a ship out of the fight."""
    return total >= G[G_FIGHT_ON] if G[G_FIGHT_ON] else x >= 16


@njit(cache=True)
def gambles(t, x, hx):
    return x >= 8 and (hx[t, A_GAMBLE] == GAMBLE_EARLY or (hx[t, A_GAMBLE] == LAST_RESORT and x >= 16))


@njit(cache=True)
def hurt(t, src, d, base, inside, rnd, S, W, G, field, bp, dp_lost, dis, state, hx, mfx, first_dis, out, log, ln, tr):
    """Applies d damage to ship t. `base` is the weapon's own damage, which sets how big a fire it starts. Damage from
    `inside` the ship, such as a fire, skips the power field, armor and Buffer Points."""
    again = True
    while again and state[t] == 0:
        again = False
        L = note(log, ln, rnd, EV_HIT); L[2] = t; L[3] = d; L[4] = L[5] = L[6] = 0
        if not inside:
            a = min(d, field[t]); field[t] -= a; d -= a
            L[4] = a; L[5] = min(d, S[t, DR])
            d = max(0, d - S[t, DR])
            a = min(d, bp[t]); bp[t] -= a; d -= a
            L[6] = a
        x = 0; tr[2] = 0; tr[3] = -1
        if S[t, FIGHTER] and d >= 3 * S[t, DP]: out[t, O_WRECK] += 1       # destroyed, not just crippled
        if d > 0:
            x = wound_disruption(d, S[t, DP], dp_lost[t], G[G_STRUCT] - S[t, SOFT], tr)
            if x: x += S[t, BRITTLE]
            dp_lost[t] += d
            if src >= 0: out[src, O_DEALT] += d
        gamble = gambles(t, x, hx)
        L[7] = d; L[8] = dp_lost[t]; L[9] = tr[0]; L[10] = tr[1]; L[11] = tr[2]; L[12] = tr[3]; L[13] = tr[4]
        L[14] = 0 if gamble else x; L[15] = dis[t] + L[14]; L[16] = not gamble and finished(x, dis[t] + x, G); L[17] = bp[t]; L[18] = field[t]; L[19] = x if gamble else 0; L[20] = inside
        if x >= 8 and S[t, TINDER]:
            die = np.random.randint(1, 7); L = note(log, ln, rnd, EV_TINDER); L[2] = t; L[3] = die
            if die <= 2: L[4] = S[t, DP] * S[t, TINDER] // 100; hx[t, A_FIRE] += L[4]; hx[t, A_LIT] = src; out[t, O_FIRE] += 1
        if x: again = suffer(t, src, x, base, rnd, S, W, G, dis, state, hx, mfx, first_dis, out, log, ln)
        inside = True                          # a second helping has already come through the armor


@njit(cache=True)
def hit_part(t, src, w, d, base, rnd, S, W, G, field, bp, dp_lost, dis, state, hx, mfx, first_dis, out, log, ln, tr):
    """A shot aimed at an exposed component, which has its own armor and DP. Past a third of its DP every hit takes a CON roll,
    past all of it the roll is at -2, and at twice its DP it is gone. Losing it puts a Light Damage roll on the ship."""
    L = note(log, ln, rnd, EV_PART_HIT); L[2] = t; L[3] = src; L[4] = w; L[5] = d; L[10] = -1; L[11] = L[12] = 0
    a = min(d, field[t]); field[t] -= a; d -= a
    L[6] = a; L[7] = min(d, S[t, EXP_DR]); d = max(0, d - S[t, EXP_DR])
    hx[t, A_PART] += d; lost = hx[t, A_PART]; full = S[t, EXP_DP]; gone = lost >= 2 * full
    if d and 3 * lost >= full and not gone:
        L[10] = roll(); L[11] = -2 if lost >= full else 0; L[12] = L[10] + G[G_STRUCT] + L[11] - 10; gone = L[12] < 0
    L[8] = d; L[9] = lost; L[13] = gone; L[14] = field[t]
    if not gone: return
    hx[t, A_PART_OUT] = 1; shut_down(t, S[t, EXPOSE], GONE, W, hx, mfx)
    x = wound_disruption(1, S[t, DP], S[t, DP] // 2, G[G_STRUCT] - S[t, SOFT], tr)
    if x: x += S[t, BRITTLE]
    gamble = gambles(t, x, hx)
    L = note(log, ln, rnd, EV_HIT); L[2] = t; L[3] = L[4] = L[5] = L[6] = L[7] = 0
    L[8] = dp_lost[t]; L[9] = tr[0]; L[10] = tr[1]; L[11] = tr[2]; L[12] = tr[3]; L[13] = tr[4]
    L[14] = 0 if gamble else x; L[15] = dis[t] + L[14]; L[16] = not gamble and finished(x, dis[t] + x, G); L[17] = bp[t]; L[18] = field[t]; L[19] = x if gamble else 0; L[20] = 1
    if x: suffer(t, src, x, base, rnd, S, W, G, dis, state, hx, mfx, first_dis, out, log, ln)


@njit(cache=True)
def seize(w, i, die, rnd, W, ready_at, log, ln, rec):
    """A gun with a defect shuts down on a poor roll, until the end of the next round or longer."""
    ready_at[w] = max(ready_at[w], rnd + 2 + W[w, W_STALL])
    if rec: L = note(log, ln, rnd, EV_SEIZED); L[2] = i; L[3] = w; L[4] = die; L[5] = W[w, W_SEIZE]; L[6] = 1 + W[w, W_STALL]


@njit(cache=True)
def explode(boomed, pos, phase, rnd, S, W, G, field, bp, dp_lost, dis, state, hx, mfx, first_dis, out, log, ln, tr):
    """Ships with an unstable reactor blow up once they are knocked out, and hurt every ship in the tick. One may set off the next."""
    more = True
    while more:
        more = False
        for i in range(S.shape[0]):
            if S[i, BOOM] == 0 or state[i] != 1 or boomed[i]: continue
            boomed[i] = 1; more = True; hx[i, A_BLOWN] = 1; base = S[i, DP] * S[i, BOOM] // 100; alone = True
            for t in range(S.shape[0]):
                if t == i or state[t] or pos[t] != pos[i]: continue
                alone = False; d = damage_done(base, False, 0, 0, tr)
                L = note(log, ln, rnd, EV_EXPLODE); L[2] = i; L[3] = t; L[4] = tr[0]; L[5] = base; L[6] = d; L[7] = phase
                hurt(t, i, d, base, False, rnd, S, W, G, field, bp, dp_lost, dis, state, hx, mfx, first_dis, out, log, ln, tr)
            if alone: L = note(log, ln, rnd, EV_EXPLODE); L[2] = i; L[3] = -1; L[5] = base; L[7] = phase


@njit(cache=True)
def ram(i, t, rnd, dfn, off, S, W, G, field, bp, dp_lost, dis, state, hx, mfx, first_dis, out, log, ln, tr):
    """A Pilot roll with Offense, less the target's Defense. Both ships take the same Impact damage, from a tenth of the rammer's DP."""
    die = roll(); ease = eased(-dis[i] - dfn[t], S[i, PILOT_LV]); m = die + S[i, PILOT] + ease + off[i] - 10
    base = S[i, DP] // 10; d = 0; tr[0] = -1
    if m >= 0: d = damage_done(base, False, 0, m, tr); out[i, O_RAM] += 1
    L = note(log, ln, rnd, EV_RAM)
    L[2] = i; L[3] = t; L[4] = die; L[5] = S[i, PILOT]; L[6] = dis[i]; L[7] = ease; L[8] = off[i]; L[9] = dfn[t]; L[10] = m; L[11] = base; L[12] = tr[0]; L[13] = d
    if m < 0: return
    hurt(t, i, d, base, False, rnd, S, W, G, field, bp, dp_lost, dis, state, hx, mfx, first_dis, out, log, ln, tr)
    hurt(i, t, d, base, False, rnd, S, W, G, field, bp, dp_lost, dis, state, hx, mfx, first_dis, out, log, ln, tr)


@njit(cache=True)
def grab(i, t, rnd, S, dis, fx, off, dfn, hx, log, ln, rec):
    """Forcing a boarding: a Pilot roll less the target's Defense rating and its Defense this round, then a grapple contest
    that only equipment changes. Returns 1 if the ships are locked together."""
    sick = dis[i] + fx[i, F_VIRUS]
    die = roll(); rating = max(0, S[t, DEF]); ease = eased(-sick - rating - dfn[t], S[i, PILOT_LV]); m = die + S[i, PILOT] + ease + off[i] - 10
    a = b = -1; mine = 2 + S[i, GRAPPLE]; his = 4 if S[t, SLICK] else 2; held = 0
    if m >= 0:
        a = b = 0
        while a + mine == b + his: a = roll(); b = roll()
        held = a + mine > b + his
    if held: hx[i, A_CLAMP] = firmness(a + mine - b - his - 1); hx[i, A_DOCK] = t + 1; hx[t, A_HELD] = i + 1; hx[i, A_BREACH] = hx[i, A_BRIDGE] = hx[i, A_SECURITY] = hx[i, A_COMPUTER] = 0
    if rec:
        L = note(log, ln, rnd, EV_DOCK)
        L[2] = i; L[3] = t; L[4] = die; L[5] = S[i, PILOT]; L[6] = sick; L[7] = ease; L[8] = off[i]; L[9] = dfn[t]; L[10] = rating; L[11] = m
        L[12] = a; L[13] = b; L[14] = mine; L[15] = his; L[16] = held
    return 1 if held else 0


@njit(cache=True)
def firmness(m):
    """How firm a grapple won by m is, or how far one is loosened: the core rules' Standard, Major, Critical and Catastrophic Success."""
    return 1 if m <= 3 else 2 if m <= 6 else 3 if m <= 9 else 4


@njit(cache=True)
def struggle(i, t, tighten, again, pulling, burning, dodges, rnd, S, G, hx, log, ln, rec):
    """The core rules' Break Grapple, by the ship that is held, or the grappler's try for a firmer hold. Either takes the
    pilot 5 REA. A grapple contest decides it, so only equipment counts, and for the ship that is held also nitro and a Hard
    Burn. Returns 1 if a held ship is loose or a try for a firmer hold was not a failure."""
    if dodges[i] <= 0 or (hx[i, A_ENGINE] and not tighten): return int(tighten)     # a ship cannot pull without its engine
    dodges[i] -= 1; g = i if tighten else t; nitro = 0 if tighten or not pulling[i] else G[G_NITRO_PULL]; burn = 0 if tighten or not burning[i] else G[G_BURN_PULL]
    mine = 2 + (S[i, GRAPPLE] if tighten else 2 * (S[i, SLICK] > 0)); his = 2 + (2 * (S[t, SLICK] > 0) if tighten else S[t, GRAPPLE])
    a = roll(); b = roll(); m = a + mine + nitro + burn - b - his; before = hx[g, A_CLAMP]; level = before
    if m >= 0:
        if not tighten: level = max(0, before - firmness(m))
        elif firmness(m) > before: level = firmness(m)
        elif firmness(m) == before: level = min(4, before + 1)
    hx[g, A_CLAMP] = level
    if rec:
        L = note(log, ln, rnd, EV_CLAMP)
        L[2] = i; L[3] = t; L[4] = tighten; L[5] = a; L[6] = mine; L[7] = b; L[8] = his; L[9] = m; L[10] = before; L[11] = level; L[12] = burn; L[13] = nitro; L[14] = again
    if level == 0: undock(t, i, rnd, hx, log, ln, rec)
    return int(m >= 0) if tighten else int(level == 0)


@njit(cache=True)
def undock(i, t, rnd, hx, log, ln, rec):
    hx[i, A_DOCK] = 0; hx[t, A_HELD] = 0
    if rec:
        L = note(log, ln, rnd, EV_UNDOCK); L[2] = i; L[3] = t


@njit(cache=True)
def board(i, t, rnd, S, G, hx, log, ln, tr, rec):
    """One round for the boarders of ship i on ship t: break through the hull, then win the fight for the bridge, then beat the
    security system and the central computer. Returns whether the ship is theirs."""
    if hx[i, A_BREACH] == 0:                   # without a penetrator, a gun has to open the hull in the fire phase
        if S[i, PENETRATOR] == 0: return False
        d = damage_done(2050, False, 0, 0, tr); hole = d - S[t, DR] >= 100
        if hole: hx[i, A_BREACH] = 1
        if rec:
            L = note(log, ln, rnd, EV_BREACH); L[2] = i; L[3] = t; L[4] = -1; L[5] = tr[0]; L[6] = d; L[7] = S[t, DR]; L[8] = hole
        return False
    if hx[i, A_BRIDGE] == 0:
        a = roll(); b = roll(); mine = 2 + S[i, MARINES]; his = 2 + S[t, MARINES]; m = a + mine - b - his; res = 1 if m >= 3 else -1 if m <= -3 else 0
        lost = 0
        if res == 1: hx[i, A_BRIDGE] = 1
        elif res == -1:
            hx[i, A_PARTY] = 0
            if S[i, MARINES]: S[i, MARINES] = 0
            else:                              # they were its own crew, and it is short-handed without them
                lost = 2
                for k in (PILOT, ENG, SENS): S[i, k] -= lost
        if rec:
            L = note(log, ln, rnd, EV_BOARDERS); L[2] = i; L[3] = t; L[4] = a; L[5] = mine; L[6] = b; L[7] = his; L[8] = m; L[9] = res; L[10] = lost
        if res == -1: undock(i, t, rnd, hx, log, ln, rec)
        return False
    a = -1 if hx[i, A_SECURITY] else roll(); b = -1 if hx[i, A_COMPUTER] else roll(); bonus = G[G_TEAM] - 2 - S[t, SECURITY]
    if a + bonus >= 13: hx[i, A_SECURITY] = 1
    if b + bonus >= 13: hx[i, A_COMPUTER] = 1
    won = hx[i, A_SECURITY] and hx[i, A_COMPUTER]
    if rec:
        L = note(log, ln, rnd, EV_SEIZE); L[2] = i; L[3] = t; L[4] = a; L[5] = b; L[6] = bonus; L[7] = 13; L[8] = hx[i, A_SECURITY]; L[9] = hx[i, A_COMPUTER]; L[10] = won
    return won


@njit(parallel=True, cache=True)
def simulate(n, seed, S, W, plans, G):
    """n independent fights. plans is [groups, situations, plan columns] or a stack of m such
    arrays, used in turn, so a side can mix its plans. Returns how the fights ended (see ENDS),
    how many lasted each number of rounds, and per-ship totals."""
    T = 16
    res = np.zeros((T, len(ENDS)), np.int64); length = np.zeros((T, G[G_MAX] + 1), np.int64)
    out = np.zeros((T, S.shape[0], len(OUT)), np.int64)
    m = plans.shape[0]
    for c in prange(T):
        mine = np.zeros((S.shape[0], len(OUT)), np.int64)   # each thread keeps its own totals
        log = np.zeros((1, LOG_WIDTH), np.int64)                  # scratch only: nothing is recorded
        for f in range(c, n, T):
            r, k, _, how = fight(seed + f, S, W, plans[f % m], G, mine, log)
            if how: res[c, how] += 1
            res[c, r % 4] += 1; res[c, 7] += r == 4; length[c, k] += 1
        out[c] = mine
    return res.sum(0), length.sum(0), out.sum(0)
