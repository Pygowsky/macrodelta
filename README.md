# MacroDelta

A League of Legends coaching platform for the Sky's The Limit 2026 Cloud9 x JetBrains Hackathon (Category 2).

MacroDelta will combine two lenses:

1. **Objective trades and mid/late macro**: what a team gets back when it gives up a dragon, Voidgrubs, Herald or Baron.
2. **First Selection series prep**: side, pick order and series-depth tendencies for an upcoming opponent.

> Status: Phase 0 (data inspection). There is no app to run yet.

## Data

MacroDelta reads GRID match data from a local clone of the hackathon data repository, placed next to this one:

```
hackathon/
├── stl-hackathon-2026-grid-starter/   (licensed data, never committed here)
└── macrodelta/
```

The data is proprietary and is not part of this repository. Match data is provided by GRID. This project is not endorsed by Riot Games.

To reproduce the Phase 0 inspection (Python 3.14, standard library only):

```
.venv\Scripts\python.exe scripts\inspect_data.py
```

## License

The code is released under the [MIT License](LICENSE). The license does not cover the GRID match data.
