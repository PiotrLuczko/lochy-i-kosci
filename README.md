# Dungeons & Dice

Polska wersja: [README.pl.md](README.pl.md)

A pen-and-paper game to print out. You go into a dungeon, fight monsters, collect
treasure and beat the boss — all you need is a printout, a pencil and a d6.
No Game Master: the map says what is in a room, the tables say what happens.

**60 ready-made maps**, three levels of rules, a pocket edition and a variant with no dice at all.

Everything is made from JSON data and jinja2 templates, rendered by headless Chrome.
The dungeon generator is deterministic — the same seed always gives the same board.

The game was written in Polish as *Lochy i Kości*. The English edition is built from the
same data and templates, translated through the catalog in `i18n/en.json`.

![Maps 1 and 6 of Quick Dungeon: the first room of the Crypts of Ashen Ridge and the throne room of its boss](docs/images/maps-en.png)

![The Full Quest classes sheet, the pocket edition folded from one A4 sheet, and the paper die with hero and monster stands](docs/images/sheets-en.png)

---

# For players

## Where to start

Download the ready PDFs from the [latest release](https://github.com/PiotrLuczko/lochy-i-kosci/releases/latest), choose a system
and print its kit:

| File | For whom | Session | Pages |
|---|---|---|---|
| `KIT-kids.pdf` | children, a first game of this kind | 10-15 min | 17 |
| `KIT-crawl.pdf` | a quick game for an evening | 20-40 min | 42 |
| `KIT-rpg.pdf` | a full RPG with a character who grows | 1-2 h | 45 |

The first page of every kit is the **contents with a print checklist** — what to print
and how many copies. The release also has `dungeons-and-dice-en.zip`: every sheet as a
separate file, with the pocket editions, in one folder per system (`kids/`, `crawl/`, `rpg/`).

You do not have to print everything at once. For the first evening you need the rules,
the tables, a character sheet and the six maps of the first quest.

## Pocket editions

In the zip, `*/pocket/zine-GAME-pocket-dungeon.pdf` — **the whole game in one booklet**:
simplified rules for a single d6 and **five mini dungeons** drawn right on the pages.
You need no other sheets for it — just a die and a pencil.

The other files in `pocket/` are cheat sheets: the full rules and tables in the same
format, to keep next to the big maps.

One A4 sheet folds into an **8-page A7 booklet** the size of your palm.
Three folds and one cut; the instructions with a diagram are on the second page of the file.

`*/pocket-no-dice/` — the same, plus **600 ready-made rolls in a table** and
two ways to roll without dice: a hexagonal pencil and a coin. For a trip where the
dice stay at home.

## How to play

1. Roll a **d6** — you may move through that many rooms.
2. Go up, down, left or right — but **never through a thick black line**, that is a wall.
3. You start on the green **START** square — where there is a breach in the outer wall.
4. Stepping into a room with an icon ends your move. The icon tells you which table to roll on.
5. Fill in the corner of a resolved room in pencil.
6. Find the **key**, open the **locked door** and beat the **boss** in the farthest room.

Six maps make one **quest** of rising difficulty, ending with a fight against the Quest Lord.
Your character goes from map to map with their gold and equipment.

## Tips

- Play in **pencil** or use the counters from the token sheet — then one printed map
  lasts for dozens of games.
- Slip the maps into sleeves and write with a dry-erase marker, if you have one.
- No dice? The token sheet has a **paper d6 with flaps** — it folds together without glue.
- Run out of maps? The **“Draw your own dungeon”** sheets give you as many new ones as you like.

---

# For builders

## Requirements

- **Python 3** with `jinja2`
- **google-chrome** — renders HTML → PDF (headless)
- **poppler-utils** — `pdfinfo` (checks the page size), `pdftoppm` (PNG previews)
- **pdfunite** — merges the kits

There is no install step and no virtualenv — everything runs with `make` from the
project directory.

## Building the PDFs

```bash
make all
```

Builds **everything** into `out/`, in English and in Polish. It runs the validation
(`make check`) first, so you cannot build a kit with a broken map. It takes a few minutes —
Chrome renders 37 documents for each language.

```bash
LANGUAGES=en make all     # only the English edition; works for make check-content and make preview too
```

Output:

| Path | What it is |
| --- | --- |
| `out/en/<system>/a4/*.pdf` | single A4 sheets, numbered in print order |
| `out/en/<system>/a4/KIT-<system>.pdf` | all the A4 sheets merged into one file |
| `out/en/<system>/pocket/*.pdf` | an 8×A7 zine on a landscape A4 sheet |
| `out/en/<system>/pocket-no-dice/*.pdf` | the same, plus a table of 600 rolls |

Systems (folders in `out/en/`): `kids` (Little Heroes), `crawl` (Quick Dungeon), `rpg` (Full Quest).
The Polish edition in `out/pl/` keeps its Polish folder and file names:
`out/pl/dzieci/kieszonkowe/…`, `01-zasady.pdf`, `KOMPLET-<system>.pdf`.

`out/` is not kept in the repository. Pushing a tag such as `v1.1.0` builds the same files
on GitHub Actions and publishes them as a release.

Narrower runs, when you do not need everything:

```bash
make kids        # just one system
make crawl
make rpg
make low         # everything in the low-ink edition (--ink low)
```

The numbers in the file names (`01-rules`, `02-character-sheet`) set the order in which
`pdfunite` merges the kit — renaming a file changes its place in `KIT-*.pdf`.

## Validation

```bash
make check
```

Two checks, neither renders anything — seconds, not minutes:

- **75 maps** — the 60 large A4 boards and the 15 mini dungeons from the booklets: whether each
  can be completed, you can get from the start to the boss, the key lies before the door it
  opens, and no room is cut off.
- **the random number table** — whether its 1200 d6 rolls are evenly spread and its boxes
  numbered without gaps. It stands in for the die in the no-dice edition, so a skew
  spoils the whole game.

```bash
make test
```

**90 tests** (unittest): the structure of the data in `data/*.json`, the maps, the combat balance,
the completeness of the translation, and the agreement between the tables and the rules
printed on the sheets. That last group catches a gap you cannot see in any single file —
a table that says something other than the rules next to it.

**Run it after every change to `data/`.** The balance thresholds are in `TestBalance`, the
limits on monster abilities in `TestFightsAreWinnable`, both in `tests/test_game.py`.

```bash
make check-layout
```

Finds sheets whose **content gets cut off**. Pages have a fixed height and
`overflow: hidden`, so anything extra disappears without a trace — that is how the gold
and gem tables were once lost. The diagnostic run renders the sheets on a 210×600 mm page
and measures how far the ink reaches; anything past 297 mm (210 mm for the booklets) is
reported.

**Run it after every change to `templates/`.** The PDFs from this run are temporary and
have the wrong page size — rebuild with a plain `make all` afterwards.

```bash
make check-content
```

Checks that **the content of `data/*.json` really reached the PDFs** and that the files
have fixed metadata (the build is reproducible down to the byte: two runs on the same
data give identical files, so `git status` stays clean after `make all`). Measuring the
ink cannot see text swallowed inside `overflow: hidden` — a booklet panel can cut off the
last three rows of a table without spilling off the page. This check takes the last entries
of the tables and looks for them in the finished files. In the English edition it also
reports any Polish word left in a PDF. Run it after `make all`.

## Balance

```bash
make simulate                                   # 60 repeats
python3 build/simulation.py --repeats 200        # ~48,000 games, more precise
```

A bot plays the games and prints a report: the share of wins per system, per map and per
character class. Run it after every change to the stats of monsters, classes or bosses —
the thresholds to hit are in `tests/test_game.py::TestBalance`.

## Looking without printing

```bash
make preview
```

Writes PNG renders to `out/<language>/_preview/`: the first page of every PDF plus a few
maps from different quests. Quicker than opening forty files.

```bash
make clean       # deletes out/ and the intermediate HTML
```

## Changing the content

The game content lives in `data/*.json`; the templates in `templates/` only lay it out on
the page. A new monster, spell or treasure is an edit of the JSON and `make all`.

The Polish text is the source. Every new piece of Polish text — in the data, a template or
a script — needs an English entry in `i18n/en.json`, or `make test` fails.
`python3 build/i18n_sources.py missing en` lists what is missing. In the templates, prose
goes in `{% trans %}…{% endtrans %}` and labels in `{{ _("…") }}`; in the data, only the
fields listed in `TRANSLATED_FIELDS` (`build/i18n.py`) are translated.

Draw icons in `assets/svg/icons.svg` as `<symbol id="icon-name">`, with no emoji or icon
fonts, so the print looks the same on every machine.

Do not change `base_seed` in `data/campaigns.json` without need: it invalidates every
map that has already been printed.

The history of decisions and abandoned directions: [`SESJA.md`](SESJA.md) — a journal
written in the past tense, in Polish, not a description of the current state.
