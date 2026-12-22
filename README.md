# MacroDelta

A League of Legends coaching platform for the Sky's The Limit 2026 Cloud9 x JetBrains Hackathon (Category 2).

MacroDelta will combine two lenses:

1. **Objective trades and mid/late macro**: what a team gets back when it gives up a dragon, Voidgrubs, Herald or Baron.
2. **First Selection series prep**: side, pick order and series-depth tendencies for an upcoming opponent.

> Status: Phase 1 (ingestion). The pipeline builds `macrodelta.db`; there is no app to run yet.

## Data

MacroDelta reads GRID match data from a local clone of the hackathon data repository, placed next to this one:

```
hackathon/
├── stl-hackathon-2026-grid-starter/   (licensed data, never committed here)
└── macrodelta/
```

The data is proprietary and is not part of this repository. Match data is provided by GRID. This project is not endorsed by Riot Games.

Set `STL_DATA_DIR` if the clone lives elsewhere. Everything below needs Python 3.14 and only the standard library:

```
.venv\Scripts\python.exe -m macrodelta.ingest                (builds macrodelta.db)
.venv\Scripts\python.exe -m unittest discover -s tests -t .  (rules, database and raw-feed checks)
.venv\Scripts\python.exe scripts\contest_sensitivity.py      (how the contest radius was chosen)
.venv\Scripts\python.exe scripts\inspect_data.py             (corpus inspection report)
```

`macrodelta.db` is derived from the licensed data, so it is git-ignored and must never be committed.

Contest, trade and previous-loser fields are inferred. Their exact rules are stored in the `build_info` table. The feed never records which team held First Selection.

## License

The code is released under the [MIT License](LICENSE). The license does not cover the GRID match data.
