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

**Start values:** 10 ticks apart, pilots at +2 Professional, an engineer at +2 Professional, gunners at +4 Professional.

Captains work out their own tactics unless you give orders. Each side tries plans against the other until neither gains by switching. That is the best the search found, not proof that nothing better exists, and differences under about 2 points are noise.

## Your own ships

The ships come from `Ships and Battle Setup.xlsx`. Open a copy in Google Sheets or Excel, add a row to the Ships tab, and save it as .xlsx. Then use "Load a ships spreadsheet" at the top of the viewer. The sheet's formulas work out the statistics, so save it from a program that calculates them.

## Longer studies

The same engine runs from a terminal, for price tables and test batteries:

| Command | What it does |
|---|---|
| `python simulate.py battle "Ships and Battle Setup.xlsx"` | Fights the battle on the Battle tab |
| `python simulate.py watch "Ships and Battle Setup.xlsx"` | Prints one fight |
| `python simulate.py price "Ships and Battle Setup.xlsx"` | Prices every weapon and upgrade on a Pinnace |
| `python simulate.py rivals "Ships and Battle Setup.xlsx"` | Fights and flees every standard opponent |
| `python simulate.py checks "Ships and Battle Setup.xlsx"` | Mirror matches, crew skill, sensors, missiles, escape and more |

Add `--ship "Night Raid"` to use another ship, `--only laser` to run part of a table, or `--fixed` for one plan all fight. Add `--crew` to choose the crew for prices. The price and check tables take 20 to 40 minutes. Results go to the `results` folder. [How the studies work](docs/studies.md) explains the tactics search and the prices.

**Goals:** "cripple" wins by disabling every enemy. "Cripple or run" may break off, and getting away is a draw. "Escape" wins by staying 10 ticks clear for 3 rounds. "Board" wins by crippling, or by capturing the enemy at 0 km.

## Files

`engine.py` has the combat rules, `tactics.py` the search for tactics, `story.py` turns a fight into steps, `sheets.py` reads the spreadsheet, and `app.py` with `ui` is the viewer. To check the rules against the rulebook's examples, run `pip install pytest`, then `python -m pytest tests`.
