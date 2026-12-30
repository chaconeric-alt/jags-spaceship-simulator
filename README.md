# JAGS Combat Viewer

Fight JAGS spaceships against each other, watch every roll, and find out who wins over thousands of fights.

![Watching a fight, one step at a time](docs/watch.png)

## Get it running

**Windows:** go to [Releases](../../releases/latest), download **JAGS-Combat-Viewer-Windows.zip**, right-click it and choose Extract All, then double-click **Start (Windows)** in the new folder. There is nothing else to install. If Windows says it protected your PC, choose More info, then Run anyway; it says that about any download it hasn't seen before.

**Mac or Linux:** install Python 3.11 or later from [python.org](https://www.python.org/downloads/), choose Code > Download ZIP on this page and unzip it. Then open a terminal in that folder and run `sh start.sh`.

The viewer opens in your web browser but runs only on your computer. Keep the small black window open while you use it, and close it to stop. The first start takes up to a minute while the engine gets ready.

## Use it

1. **Set up.** Click a ship to see its statistics. Its "Rules check" line warns when the weapons need more hardpoints than the hull has. Add ships to side A and side B with the + buttons, and set how many of each. Open "Crew and orders" for skill levels, single gunners, the engineer and an assistant, a captain, a pilot flying alone, and what the crew generally does.
2. **Choose the kind of run.** "One battle" puts everyone in the same fight, so one ship can face several. "One against a spread" fights each opponent in turn.
3. **Set the starting distance and the number of fights**, then run. One fight opens straight away. Several thousand give you win rates, fight lengths and tactics, and you can still watch any one of them.
4. **Watch.** Step through by step, phase or round (arrow keys work too), or let it play. The combat log shows every roll and modifier. Click a line to go to that moment, tick "Whole fight" to read it all, or save it as text.

**Trial rules.** Tick "Trial rules" at the bottom of the set-up screen to try gear, weapons, a fighter, crews, surprise attacks, weaker missile screens and ship defects that are proposed but not official. Each ship then gets a box of trial gear, with prices, and a box of defects that make it cheaper. They work with any ships spreadsheet and change nothing in it. [What each one does and how it tested](docs/studies.md#trial-rules).

**Start values:** 6 ticks apart, pilots at +2 Professional, an engineer at +2 Professional, gunners at +4 Professional.

Captains work out their own tactics unless you give orders. Each side tries plans against the other until neither gains by switching. That is the best the search found, not proof that nothing better exists, and differences under about 2 points are noise.

## Design a ship

![Designing a ship](docs/design.png)

1. Open **Design a ship** and copy a ship from the list, or start from a bare hull.
2. Click a part of the outline to change it: a hardpoint, engines, armor, power field, equipment or the hull itself. Large ships show their batteries, with the size of each hardpoint. Prices follow the class of the hull, and the Changes box lists what is different from the original and what each difference costs.
3. **Run the test** fights the design against the original, any other ship, or every standard opponent, and shows how the chance of winning changed. Change one thing at a time to see what that thing is worth.
4. **Save to the list** adds the ship to the list and to a row of the ships spreadsheet. Ships that came with the list stay as they are; save your version under another name.

## Share ships with a group

A group can keep its ships in one Google Sheet. The sheet's owner sets this up once: open **Shared list** at the top of the viewer and follow "For the sheet's owner", which adds a [small script](ui/google-sheet.gs) to the sheet and gives a link ending in /exec. Everyone pastes that link under **Shared list** once. From then on the viewer gets the latest ships when it starts, and saved designs go to the sheet for everybody. Anyone with the link can read that sheet and add designs, so share it like a password. The script cannot reach other files, and it leaves rows not made in the viewer alone.

Without the script, "Copy this ship into a spreadsheet by hand" on the design screen gives a row to paste into the Ships tab. To bring a sheet's ships into the viewer, download it as .xlsx and use **Load a ships spreadsheet**.

The viewer keeps your ships in `My ships.xlsx`, inside its `app` folder on Windows. When you move to a new version, load that file into it. Leave out a file from version 1.5 or earlier, because its designs have the old prices. A file from version 1.8 or earlier keeps the old missile rules, with one Missile Tube for everything.

## Longer studies

The same engine runs from a terminal, for price tables and test batteries:

| Command | What it does |
|---|---|
| `python simulate.py battle "Ships and Battle Setup.xlsx"` | Fights the battle on the Battle tab |
| `python simulate.py watch "Ships and Battle Setup.xlsx"` | Prints one fight |
| `python simulate.py price "Ships and Battle Setup.xlsx"` | Prices the weapons and upgrades of a ship's class, on a Pinnace unless you name a ship |
| `python simulate.py rivals "Ships and Battle Setup.xlsx"` | Fights and flees every standard opponent |
| `python simulate.py checks "docs/rebalance/Ships and Battle Setup, old rules.xlsx"` | For the old rules: mirror matches, crew skill, electronic warfare, missiles, resisted attacks, escape, System Failure, boarding, ramming, breaking a grapple, larger ships, weapon classes and more |

Add `--ship "Stock Clipper"` to use another ship, `--only laser` to run part of a table, or `--fixed` for one plan all fight. Add `--crew` to choose the crew for prices. The price table takes about an hour and the full set of checks several hours, longer still with very large ships. Results go to the `results` folder. [How the studies work](docs/studies.md) explains the tactics search and the prices.

**Goals:** "cripple" wins by disabling every enemy. "Cripple or run" may break off, and getting away is a draw. "Escape" wins by staying 11 ticks clear for 3 rounds. "Board" wins by crippling, or by grappling the enemy at 0 km, breaking in and taking the bridge, the security system and the computer.

## The rules and numbers in use

`Ships and Battle Setup.xlsx` has one stock ship for each hull, with standard autocannons in every hardpoint, to copy and vary. Hulls, weapons and upgrades are priced by class. Fights start 6 ticks apart, and a ship is out once its disruption adds up to 16. [How the studies work](docs/studies.md#hardpoints-batteries-and-pace) explains hardpoint sizes, batteries, split guns and the rest.

Version 1.5 and earlier used other ships, prices and rules. The viewer still fights battles from a spreadsheet of that kind, but the designer does not use its prices. The old spreadsheet and the drafts in between are in [docs/rebalance](docs/rebalance).

## Files

`engine.py` has the combat rules, `tactics.py` the search for tactics, `story.py` turns a fight into steps, `sheets.py` reads the spreadsheet, `design.py` works out designs and writes them to it, `shared.py` talks to a shared Google Sheet, `trial.py` has the trial rules, and `app.py` with `ui` is the viewer. To check the rules against the rulebook's examples, run `pip install pytest`, then `python -m pytest tests`.
