# How the studies work

## How captains play
Each captain has a set of orders: the range to hold, whether to favor offense or defense, success points kept back from movement, how gunners shoot, what the engineer does, and the worst shot worth taking with a slow weapon, which missiles to shoot down, when to stop and repair, when to launch missiles, which missiles are worth a flare, whose roll the captain's Tactics helps, and whether a lone pilot saves REA to dodge. Captains read the situation every round and can have different orders when even, when the enemy is disrupted, when disrupted themselves, and while either side's slow weapons recharge.

The two sides take turns improving their orders against each other until neither gains by switching. When no single plan is best, a captain mixes several, and the results show how often to use each. "Unsettled" is how much a better plan might still add. This is the best the search found, not proof that no cleverer play exists. Treat differences under about 2 points as noise.

## Prices

With prices by class, the target is $95 a point of win chance on a Pinnace, times 0.5 for light craft and 2, 4, 20, 50 and 100 for the classes above. The rest of this section is about the old spreadsheet, which has flat prices.
Each version of a ship fights the stock version. The **suggested price** charges $1,200 for each 10 points of win chance, which is 10% of a $12,000 Pinnace for 10% more wins. "Keep" means the price it has now is within 15% or $300 of that. Past 40 points the ship wins nearly every fight, so the price is a minimum. "Wait" marks nitro: it is used up in a fight, so it needs a price from what a chase earns, not from an even duel. "Not worth it" means no price would make the change pay.

These prices come from even duels. Gear that helps a chase or an escape, such as nitro, a flywheel or an extra point of Move, shows its worth in the escape and pirate chase checks instead. Use `--crew` to pick the crew on both ships.

Captains choose their own Hard Burns, within the fuel they have. See [Fuel and Hard Burns](#fuel-and-hard-burns).

## Rules the book leaves open

The program picks a reading and the "Rules to Settle" tab of the spreadsheet lists it. The main ones:

- A gun that fires as ships pass through a tick cannot fire again that round.
- Ships part by agreement when every ship still fighting is trying to escape or has broken off.
- A missile that runs out of fuel beside its target does a tenth of its damage.
- Locking on with a missile is a roll to hit that the target's Defense does not affect. If it fails, the missile stays aboard.
- Each flare costs the sensor operator 5 REA. The Sensor Operations roll at +8 must be made by the missile's targeting score, 4.
- A flywheel has levels at 10, 25, 46 and 66 points, and each adds 2 to every boost. The engineer cannot charge it and boost in the same round, so a captain picks how far to charge it first.
- A Hard Burn adds 8 maneuver points for one round, and costs a burn of fuel each time. Set `burn_rounds` in `engine.py` to 4 for the older rule.
- A ship that has no fuel left when the burn for every 10 rounds of combat comes due is out of the fight, since the book says running out ends its ability to fight. Set `run_dry` in `engine.py` to 0 to ignore that.
- A ship is out of the fight when one hit causes 16 or more disruption, unless its captain takes a System Failure roll instead and the ship comes through it.
- A ship escapes after 3 rounds at 11 or more ticks from every enemy.
- A captain who makes the Tactics roll adds their skill level (2 for most captains, 3 for an Expert) to one crew roll that round, however well the roll went. Added to a gunner's roll, it helps the ship's first shot.

## Hardpoints, batteries and pace

These came with the new numbers in `Ships and Battle Setup.xlsx`. A spreadsheet from before them, such as the one in `docs/rebalance`, leaves them off or unused. Several ships should win about 60% of fights against one ship that cost the same in all.

- **Converging courses:** tried and not adopted. When switched on for a test, from round 3 the Position Line loses an end space each round, from alternate ends, until two are left. Ships on a lost space move in with it, and nobody can move past the ends. In the same rounds every shot at a ship gets +1 to hit, then +2, and so on. Shots at missiles get nothing. The viewer has a tick box for it, and the Rules tab of a spreadsheet can set it.
- **Starting closer:** ships start 6 ticks apart, where the book has 10 under most conditions.
- **Disruption adds up:** a ship is out once its disruption reaches 16 in all, less what its engineer has repaired. Under the book only one hit of 16 or more does that. Set "A ship is out once its disruption adds up to" on the Rules tab to 0 for the book's rule.
- **Fleets give up:** a side can give up, and lose, at the end of a round with over half its ships out. Ships on their way out and space stations never do. If both sides give up at once, nobody wins. "Fleets give up from this many ships" on the Rules tab sets the smallest side that gives up, and 0 turns it off. It is off: set to 3, it made fleet battles longer, about 21.8 rounds against 13.5, and the capital ship won most of them.
- **Getting away:** the line has no ends while any ship is trying to escape or has broken off, or in a fight with a space station. Without that no ship could ever get 11 ticks clear.
- **Hardpoint sizes:** A for light craft up to G for a Behemoth. A hull's Hardpoint sizes column reads like "1C, 2B". Each takes one weapon of its size or smaller, or splits into three guns two sizes down, and two alike can join to carry one a size up, but never a weapon above the hull's own class. A weapon that takes no hardpoint, such as a Knife Laser or a virus, is limited to one of its kind to a ship.
- **Missile packs and torpedo tubes** carry their own missiles, and everything in a pack is launched on one lock-on roll. Each missile is then shot down or evaded by itself.
- **Missile tubes:** a Siege Tube fires siege missiles, which are slow and do full damage, and parasites. Two of them fit on one hardpoint. A Rocket Tube takes a whole hardpoint and fires rockets, which move 3 ticks a round, take -6 to be shot down and do 15% of a siege missile's damage. The Fires column of the Weapons tab says which kind a tube takes. In a spreadsheet without that column, as before version 1.9, any tube fires anything.
- **Split hardpoints:** three guns of one kind, two sizes below the hardpoint, for the price of one full-size gun. Each fires by itself, with its own gunner. A Pinnace hardpoint splits into light arms only (size AA, such as 12mm machine guns), which are too light to matter against a ship, so the simulator leaves them out.
- **Batteries:** hulls from Galleon class up have three, written "3E / 4D / 4C". Only one battery can fire at a given ship in a round, so battery 2 needs a second enemy. Guns and extra hardpoints outside battery 1 cost half as much.
- **Extra hardpoints:** two in all, of the hull's own size or up to three sizes smaller. A smaller one costs 65% of the full-size price on a Pinnace and 50% on a Sloop or Clipper. From a Galleon up it is 25% for any smaller size. A second costs half as much again.
- **Point defense turrets** shoot only at missiles, for 3 REA a shot, and take no hardpoint. They draw no dodges and no captain's bonus.
- **Missile screens** make one try at each missile as it closes in, up to a limit each round, without a gunner. Each try is a roll at 10, less the missile's penalty to be shot down. Before engine 1.18 it was 14, which left ships that rely on missiles almost no chance against a screen: a Clipper armed only with rockets won 3 to 5% against two ships with screens, and wins 31 to 39% with the roll at 10. A screen now stops a siege missile 56% of the time and a rocket 5%. The "Missile screen bonus" on the Rules tab sets it: 0 is a roll at 10, and 4 is the old rule. Letting a screen try only once at each missile was tested too and did little, since at 14 the first try stopped nine siege missiles in ten.
- **Ion casters** take off a power field twice what it absorbs, and **upgraded engines** give free maneuver points every round.
- **Armor by class:** from the Pinnace up, armor grows with a hull's DP to the power 0.3, so ten times the DP gives about twice the armor.
- **Viruses, EMP, tractor beams and harpoons** come in every class. Their Intensity goes up with the DP of the class's main hull.

## Fuel and Hard Burns

A ship carries 10 burns of fuel. One has gone on getting up to speed, so a fight can use 9 at the most, and a ship that uses them all has nothing left to slow down with. Every 10 rounds of combat use one as well.

- **The limit:** a captain makes up to 3 Hard Burns in a fight. Only a desperate one goes past that: one whose ship is disrupted, held by a grapple, or has lost a third of its DP.
- **When to burn:** only to get away, to chase an enemy who is getting away, or to pull loose from a grapple. The tactics search decides whether to, and how many ticks short of the wanted range is worth one.
- **Burning to attack** is a switch on the Rules tab, and is off. With it on, both ships burn at once to close in. An even fight then lasts about 3 rounds, and guns that rely on range lose much of their worth.
- **Extra fuel:** each burn of it allows one more Hard Burn, both before and after the limit. It has no price yet.

The Rules tab can change the fuel and the limit too.

## Trial rules

These are proposals, not rules. They are off unless "Trial rules" is ticked at the bottom of the viewer's set-up screen. They need no change to the spreadsheet, and nothing about them is saved in it. `trial.py` holds the numbers. With the switch off, fights come out exactly as in version 1.14.

Prices are for a Pinnace. Other classes pay in the same steps as for a stealth hull: half for light craft, double for a Sloop, and so on. The win rates come from an earlier trial version, with Pinnaces starting 6 ticks apart, 8,000 fights each and mostly one search for tactics. Read them as rough, give or take a few points. They were not run against ships of other sizes, apart from the crews.

| Trial rule | Price | What it does | How it tested |
|---|---|---|---|
| Deep Stealth | $500, plus a stealth hull | For 8 REA the sensor operator goes dark if the roll is made. The power field drops. Only an enemy sensor roll made by as much sees the ship. Not during a Hard Burn, or with an enemy within a tick. Firing gives it away for that round and the next. A missile loses the ship if its launcher cannot see it. Two unseen rounds in a row are enough to get away | 0 to 3 points more in gun fights, 38% instead of 13% against missile packs, 69% instead of 65% when running |
| Depth charges | $300, and $30 each | Dropped up to 6 ticks away where a hidden ship was last seen. They go off after a round for every 3 ticks, light up everything within a tick and do no damage | No effect that could be measured |
| Polymer shell | $400 | Buffer Points worth 30% of the ship's DP, and -1 to each maneuver limit until they are gone | |
| Defense radar | $300 | For 5 REA, the sensor operator's level is added to shots at missiles and fighters, for friends in the same tick too | 34% instead of 22% against torpedoes |
| Data link | free | Hands a Sensor Suite or ECM result to a friend in the same tick | No effect that could be measured |
| Spread fire | free | Autocannons only: +3 to hit, 40% damage, no aiming | |
| Burst cannon | $1,800 | 160 damage, one shot, -1 for each 1,000 km and another -4 for each tick past 3 | |
| Plasma bloom | $1,450 | 2,400 Impact damage to every ship in a tick up to 3 away, friends too, with no roll to hit. Destroys each missile there on 1 or 2 on 1d6 | About as good as an autocannon in duels, weak against groups |
| Strange matter torpedo | $2,350 | Half a torpedo's damage, and a fire of a quarter of it until the engineer puts it out | |
| Grenade launcher | $1,450 | A mortar with six shells at half damage | |
| Fighter | $2,500 | 300 DP and one 60-damage gun. Its pilot has a pool of Evasion points equal to their skill bonus for the whole battle, and spends them to turn hits into misses. No torpedoes: every version with them was too strong in groups | 3 beat a Drekar 56% of the time and 4 beat a Pinnace 43%, both for a little less money. But 5 beat a Pinnace 79%, at about even money, so the price is probably too low for larger groups |

Surprise always falls on side B. The attacker's share of wins between equal ships with autocannons went from 49% when both are ready to 60% (Surprised), 68% (Major), 85% (Critical) and 99% (Catastrophic). Coming from both sides gave no advantage of its own.

A tick box changes a number of a rule that already exists, for every ship in the fight. It is off until ticked, even with "Trial rules" on.

- **Siege missiles are harder to stop:** siege missiles and parasites are at -3 to be shot down, by guns and by screens. An $85,000 Clipper armed only with siege missiles won 0 and 2% against two ships with screens without it, and 18 and 29% with it. That is from 8,000 fights and one search for tactics each, so rough.

### Defects

These are for the Proxima culture, whose ships are cheap and old. Any ship can have them, one of each kind, and each takes something off its price. Every defect shows up in the combat log when it matters.

| Defect | Price cut, Pinnace | What it does | Change in win rate |
|---|---|---|---|
| Boost or shoot | $2,000 | In a round when the engineer boosts the engines or starts a Hard Burn, no gun can fire | -21 points |
| Seizing guns, bad | $1,750 | A gun shuts down until the end of the next round on an unmodified roll under 8 | -19 |
| Leaky engines | $1,300 | Enemies a tick or more away ignore 2 points of range penalty, or 4 with a working Sensor Suite | -14 |
| Weak power plant | $1,250 | In a round when the engineer boosts the engines or starts a Hard Burn, every gun is at -2 to hit | -13 |
| Weak frame, bad | $850 | -2 to structure rolls | -9 |
| Seizing guns | $800 | A gun shuts down until the end of the next round on an unmodified roll under 6 | -8 |
| Slightly leaky engines | $650 | Enemies ignore 1 point of range penalty, or 2 with a working Sensor Suite | -7 |
| Shrunken hull | $650 | The ship loses 40% of its DP and gets back half of that as Buffer Points | -7 |
| Old computers | $450 | -4 to Sensor Ops rolls, including rolls against viruses. Enemy ECM, stealth and jammers count double | -5, and far more against electronic warfare ships |
| Weak frame | $400 | -1 to structure rolls | -4 |
| Loose wiring, bad | $300 | +2 to any disruption inflicted | -3 |
| Glowing guns | $250 | The target's dodge is at +3 | -3 |
| Worn-out parts | $250 | Damage Control repairs 1 disruption for every 2 success points | -3 |
| Fire hazard | $250 | When a hit causes 8 or more disruption, 1 or 2 on 1d6 starts a fire worth 10% of the ship's DP | -2 |
| Stuttering lasers | $250 for each laser | Lasers do about 37% more damage (240 on a Pinnace), but one that rolls an unmodified 6 or less shuts down for the next two rounds, even if it hits | -3 with two lasers |
| Loose wiring | $200 | +1 to any disruption inflicted | -2 |
| Loose governor | $150 | While the ship is disrupted, the pilot is at another -2 on the roll for success points | 0 to -3 |
| Bare reactor | none | 1 more engine success point every round. In round 4 it floods the ship once with radiation of Intensity 10, and everyone aboard rolls CON at -1 or is wounded | -2 to +4, too close to tell |
| Unstable reactor | $100 | When the ship is knocked out it explodes, doing Impact damage equal to its DP to everything in the same tick, friend or foe. A ship that runs out of fuel or is captured does not | -1 |

Other classes pay in the usual steps, except where the effect was measured: leaky engines are worth $600 on light craft, $4,250 on a Sloop and $6,400 on a Clipper; a weak power plant $550, $2,500 and $5,950; a bad weak frame $500, $1,750 and $2,800; and seizing guns $250, $1,800 and $3,300. Prices for a Galleon and larger were never tested.

Each defect was fitted to laser, autocannon and canister Pinnaces and fought against eight other Pinnaces, with the Everyday crew, starting 6 ticks apart, 6,000 fights each. Averages are good to 1 to 3 points. Stuttering lasers, the loose governor and the bare reactor are Marco's, and were tested on their own on one or two Pinnaces against eight others, one run each. Price cuts are close to additive on Pinnaces and Sloops. An even swap of DP for Buffer Points is not on the list, because it makes most ships stronger.

The five trial crews run from Everyday to Elite. Each beat the one below it in 70% to 93% of fights, on ships from Drekar to Galleon.

## Electronic warfare

A sensor operator makes one roll a round, and each job costs REA. Running the Sensor Suite or ECM costs 8, as the rulebook says, so most operators can run only one of them. Running a jammer, launching a decoy, firing a flare or turning ECM on a missile costs 5. Captains choose which jobs to pay for. The rest, and the jammer, decoy and stealth hull, are house rules made for the simulator.

- **ECM on a missile:** the roll takes -4 and must be made by the missile's targeting score, 4.
- **Jammer:** if the roll is made, every enemy sensor roll that round takes -2 for each level. An operator of level 3 or higher is not affected.
- **Decoy:** when a shot hits the ship, or a missile is about to, roll 1d6 before any dodge. On 1 to 3 it hits the decoy instead and destroys it. A gunner whose sensor operator matches the launch roll is not fooled.
- **Stealth hull:** from 1 tick or more, an enemy whose sensor roll is not made by 4 takes -3 to hit and cannot launch missiles. A Hard Burn gives the ship away.

A jammer is worth nothing against a ship without electronics, so the checks try each device against the kind of enemy it is meant for, next to the same fight without it. `--only Electronics` runs them.

## Resisted attacks

Viruses, tractor beams, harpoons and EMP weapons do no damage. After a hit, the target makes a Resistance Roll (JAGS core p. 87) and suffers more the worse it fails: Standard by 1 to 3, Major by 4 to 6, Critical by 7 to 9, Catastrophic by 10 or more.

- **Resistance:** DP plus Buffer Points left, against the weapon's Intensity. The gap is divided by a tenth of the lower value. Lost DP, armor and power fields make no difference. A sensor operator's skill counts against a virus.
- **Four classes:** a targeting virus is a nuisance to gunners, a systems virus hampers every roll, a tractor beam, harpoon or EMP Cannon disables one system, and a Heavy EMP Cannon can put a ship out of the fight. The milder a class, the more Intensity its price buys.
- **Getting rid of them:** the engineer breaks the ship free or repairs what an EMP hurt, in place of a boost or damage control. The sensor operator clears viruses for 5 REA. A success undoes one step, and another for every 3 points.
- **Protection:** a Computer Firewall, Anti-Grapple System or EMP Shielding adds half the ship's DP to its Resistance against one kind.
- **Repeats do not add up,** except for disruption.

The rulebooks have the Resistance Roll but no ship weapons that use it, so the weapons, their Intensity and the protection are house rules. None takes a hardpoint. `--only Resisted` tries each one in an even fight, against protection, against every standard opponent and in a chase.

A weapon's effect is named in the Effect column of the Weapons tab. To add another kind of effect, give it a number in `EFFECTS` and a branch in `afflict`, both in `engine.py`, and a sentence in `on_resist` in `story.py`.

## System Failure, fire and radiation

A captain facing 8 or more disruption from one hit may take a System Failure roll instead: 1d10, at -4 to -8 by how bad the hit was. At 0 or less the firing captain leaves it a drifting wreck, out of the fight. Set `blow_up` in `engine.py` to 1 to have it explode instead. Otherwise the engine, crew, cargo, hull, life support, a battery or the sensors take the damage, and a hazard roll may start a fire or a radiation leak. The engineer puts fires out first, then restarts what can be restarted.

Captains have two orders for this: when to gamble (never, only at 16 or more, or already at 8), and whether restarting a system comes before repairing disruption. In `engine.py`, `gambling` set to 0 forbids the roll. `fight_on` set to a number, such as 24, keeps a ship in the fight until its disruption adds up to that much. Damage beyond repair only matters then.

## Ramming and boarding

Both need 0 km. A ram is a Pilot roll with Offense against the target's Defense, and both ships take Impact damage from a tenth of the rammer's DP.

Boarding goes in steps, about one a round: a Pilot roll less the target's Defense rating and Defense, a grapple contest that only equipment changes, a hole in the hull from a Boarding Penetrator or a gun, a fight for the bridge, and then a security roll and a computer roll. While locked together neither ship can maneuver, but both can fire.

A grappled ship can break free, by the core rules' Break Grapple. The grapple has a level from 1 to 4, set by how well the contest was won (1 to 3, 4 to 6, 7 to 9, 10 or more). At the start of each round, before anyone moves, the held ship's pilot can spend 5 REA on a new contest. Success takes off one level, or two by 4, three by 7 and four by 10. A Hard Burn that round adds 4 to the roll and nitro adds 2. Its engineer always tries the Hard Burn and it always uses nitro if it has any. A ship that breaks loose moves that same round, with whatever the burn and nitro gave it. The boarders can spend 5 REA to tighten the grapple, but if that contest fails, the held ship gets another try at once. Once the boarders hold the bridge, nobody is left to break free. If the ships part before that, the boarders are back aboard their own ship.

 A ship with the goal "board" does not blow up its prize.

## Weapon classes in the old spreadsheet

Weapons and hulls each have a class: Pinnace, Sloop, Clipper, Galleon, Cruiser or Behemoth. A ship can mount weapons of its own class or smaller. The Weapon Classes tab gives each class its damage, hardpoints and price against a Pinnace weapon, and the Weapons tab works out the larger weapons from those numbers. Range, shots a round and to-hit bonus never change. Damage was set so that a ship's standard guns take as many hits to wreck an equal ship as a Pinnace's do. Viruses, EMP cannons, tractor beams and harpoons act on the whole ship, so their Intensity follows the ship's DP. A torpedo tube fires a bigger missile, and the size comes from the class's Torpedo.

Test them with `python simulate.py checks "docs/rebalance/Ships and Battle Setup, old rules.xlsx" --only "Weapon classes"`, and price a class's weapons with `python simulate.py price "docs/rebalance/Ships and Battle Setup, old rules.xlsx" --ship "Gun Clipper"`. The price target grows with the price of the ship. Armor, shields and engine upgrades cost and do the same on every hull, so they are worth much less on a big ship.

For the same money, small ships beat one bigger ship up to the Clipper (4 Pinnaces beat a Gun Clipper 98% of the time). From the Galleon up it turns around: 5 Gun Clippers beat a Gun Galleon 14% of the time, and 5 Gun Galleons beat a Gun Behemoth 2%.

## Larger ships and stations

The Hulls tab says what is a station, how far it may move and which component can be aimed at. An exposed component is at -6 to hit and has its own armor and DP. Losing it is permanent. Up to three batteries can fire at a station, and any number at a large station, where a ship lets only one battery at a time fire at it.
