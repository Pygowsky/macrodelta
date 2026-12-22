# MacroDelta

A League of Legends coaching platform for the Sky's The Limit 2026 Cloud9 x JetBrains Hackathon (Category 2).

MacroDelta combines two lenses:

1. **Objective trades and mid/late macro**: what a team gets back when it gives up a dragon, Voidgrubs, Herald or Baron.
2. **First Selection series prep**: side, pick order and series-depth tendencies for an upcoming opponent.

> Status: Phase 4 (container and Fly.io configuration).

## Data

MacroDelta reads GRID match data from a local clone of the hackathon data repository, placed next to this one:

```
hackathon/
├── stl-hackathon-2026-grid-starter/   (licensed data, never committed here)
└── macrodelta/
```

The data is proprietary and is not part of this repository. Match data is provided by GRID. This project is not endorsed by Riot Games.

Set `STL_DATA_DIR` if the clone lives elsewhere. The pipeline and scripts need Python 3.14 and only the standard library:

```
.venv\Scripts\python.exe -m macrodelta.ingest                (builds macrodelta.db)
.venv\Scripts\python.exe scripts\contest_sensitivity.py      (how the contest radius was chosen)
.venv\Scripts\python.exe scripts\inspect_data.py             (corpus inspection report)
```

## API

```
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m uvicorn backend.main:app --port 8080
.venv\Scripts\python.exe -m pytest tests
```

Interactive docs are at `/api/docs`.

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | Always 200; `degraded` until the database is in place |
| `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/status` | Optional demo gate |
| `GET /api/meta` | Teams, eras, rules, thresholds, champion icon keys |
| `GET /api/macro/summary` | What teams get back when they give up an objective |
| `GET /api/macro/takes`, `GET /api/macro/takes/{take_id}` | Browse takes and replay one |
| `GET /api/series/matrix` | Blue/Red by First/Second pick |
| `GET /api/series/watchlist` | Signature picks and ban-out targets |

| Variable | Effect |
|---|---|
| `DB_PATH` | Database location (default `./macrodelta.db`), always opened read-only |
| `DEMO_PASSWORD` | When set, everything except health and auth needs the session cookie or `Authorization: Bearer <password>` |
| `SESSION_SECRET` | Signs session cookies. Set it in production; without it everyone is signed out when the server restarts |

## Web interface

Needs Node 24. Start the API on port 8080 first; Vite forwards `/api` to it, so the session cookie stays on one origin.

```
cd frontend
npm install
npm run dev        (http://localhost:5173)
npm run build      (type check and production build in frontend/dist)
npm test           (replay trail and map projection tests)
```

React, TypeScript and Vite only; the replay map is plain SVG. The map image and champion icons load from Riot's Data Dragon at runtime. The team, era, lens and selected take are kept in the URL, so a view can be bookmarked.

## Production container

After `npm run build`, the API also serves `frontend/dist`, so the whole app runs on one port:

```
.venv\Scripts\python.exe -m uvicorn backend.main:app --port 8080      (http://localhost:8080)
```

The `Dockerfile` packages the same thing. The image never contains the database: it is read from `DB_PATH`, and until it is there `/api/health` answers 200 with `degraded`.

```
docker build -t macrodelta .
docker run --rm -p 8080:8080 --env-file .env -v "/path/to/folder-with-db:/data" macrodelta
```

`fly.toml` runs it on Fly.io with a volume at `/data`. `DEMO_PASSWORD` and `SESSION_SECRET` are Fly secrets. Upload the database under a temporary name and rename it, because `fly sftp put` never overwrites a file and the app should never see half of one.

## Data handling

`macrodelta.db` is derived from the licensed data, so it is git-ignored and must never be committed.

Contest, trade and previous-loser fields are inferred. Their exact rules are stored in the `build_info` table. The feed never records which team held First Selection.

## License

The code is released under the [MIT License](LICENSE). The license does not cover the GRID match data.
