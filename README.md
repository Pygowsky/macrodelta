# MacroDelta

**League of Legends coaching for the Sky's The Limit 2026 Cloud9 x JetBrains Hackathon, Category 2.**

When a team gives up a dragon or Baron, what does it get back somewhere else on the map? MacroDelta answers that from 1,697 pro games, lets you replay the minute on either side of every objective, and turns the same data into side and pick-order prep for 2026's First Selection rules.

**Contents:** [Live demo](#live-demo) · [Capabilities](#core-capabilities) · [Architecture](#architecture) · [Methodology](#data-pipeline-and-methodology) · [API](#api) · [Local setup](#local-setup-and-verification) · [Deployment](#docker-and-flyio) · [Configuration](#configuration) · [Layout](#repository-layout) · [Data license](#data-licensing-and-attribution)

**How it was built with AI:** [AI_SHOWCASE.md](AI_SHOWCASE.md)

## Live demo

**<https://macrodelta.fly.dev>**

- **Access:** password-gated for judging. The password is in the testing notes of our Devpost submission.
- **First load:** the server sleeps when idle, so the first request takes a few seconds while it wakes and opens the 36.9 MB SQLite database.
- **Opening view:** LYON as the scouted opponent against Cloud9 as self-scout, `2026 Rules`, from 14:00 on.
- **Bookmarkable:** the URL keeps the scouted team, self-scout team, era, lens and selected replay (`team`, `self`, `era`, `lens`, `take`).

## Core capabilities

### Lens 1: Objective Trades

- **Major return** is the headline: how often the team that lost the objective gained an epic monster, inhibitor or tower within 60 seconds either side. It compares fairly across both seasons.
- **Gold swing** covers the same ±60 seconds. Positive always favors the selected team.
- **Filters:** objectives given up or taken, game phase, objective, response (contest, give, unclear), forced gives, truncated windows, and the 2025 patch split.
- **Trade ledger:** sorts across every matching objective, not only the visible page. Click a row to replay it.
- **Replay map:** plain SVG over Data Dragon's `map11.png` (16.24.1), with a scrubber, champion icons, event pins and a gold line. Game coordinates from (-120, -120) to (14870, 14980) map to the image, with the vertical axis flipped. Trails break at deaths, recalls and teleports, so no line ever crosses the map by mistake.
- **Honest gaps:** GRID sometimes goes 10 seconds or more without a position. The timeline hatches that stretch, held icons turn faded and dashed, a note gives the approximate gap (or says the game had ended), and playback speeds through. We never invent movement.

### Lens 2: First Selection Prep

- **2026 matrix:** Blue or Red side by First or Second Pick, with record, win rate against all teams, game length and contest rate. Filter by series format and game number.
- **Previous-game context:** where a team sat after a win or a loss. This is labeled as inferred, because GRID never records who held First Selection.
- **2025 shown honestly:** the Blue team picked first in all 1,253 games, so the app shows side results only and says why.
- **Objective share by side** for each objective type.
- **Watchlist:** Signature, Ban Target and Same-Game Flex tags with their exact rules. Split stints name each player, so a former player's champion isn't mistaken for a current threat.
- **LCK teams** are marked `2025 only`, with one click to switch rules.

Every rate shows its sample size (`n=`), and small samples are flagged.

## Architecture

```mermaid
flowchart TD
    A["stl-hackathon-2026-grid-starter<br/>licensed GRID feeds, outside this repo"] --> B["macrodelta.ingest<br/>Python standard library only"]
    B --> C[("macrodelta.db<br/>SQLite, 36.9 MB, never committed")]
    subgraph F["One Docker container on Fly.io"]
        D["FastAPI: backend/main.py"]
        E["frontend/dist"]
    end
    C -- "read-only, from a volume" --> D
    E --> D
    D -- "/api/* and static files" --> G["React + TypeScript + SVG client"]
    H["Riot Data Dragon"] -- "map and champion icons" --> G
```

- **Pipeline:** Python 3.14, reading the feeds with the standard library's `compression.zstd`. No third-party packages.
- **API:** FastAPI and Uvicorn. SQLite is opened read-only, with one short connection per request.
- **Client:** two runtime dependencies, React and React DOM. The JavaScript is about 82 kB gzipped.
- **Assets:** icons load from Data Dragon at runtime. The champion key map is committed, so the server never calls Riot.

## Data pipeline and methodology

The database covers **728 series, 1,697 games and 15,836 objective takes** by 44 teams: 1,253 games under 2025 rules and 444 under 2026 rules. Contest and trade labels are inferred from positions and events, and their exact rules are stored in the database and returned by `/api/meta`.

**What counts as a contest?** Three or more living defenders within 2,000 units of the pit in the 15 seconds before the take. One or none is a give, and two is unclear. We tested the radius against an independent sign of a fight, a kill near the pit:

| Radius | Labeled contest | Of those, had a kill nearby |
|---|---|---|
| **2,000 units (used)** | 23.1% | **61.9%** |
| 3,000 units | 35.2% | 48.8% |

The wider circle relabels 1,912 takes as contests, and only 23.5% of those had a fight.

**Comparing seasons**

- Patch 26.1 put plates on every lane turret, so returns that count plates aren't comparable between years. `major_return` leaves plates and kills out.
- Patch 15.9 changed Voidgrub and Herald timing, so 2025 can be split before and after it.
- The dataset has no 2026 LCK games, and the app never mixes the two eras.

**Data hygiene**

| Issue | What we do |
|---|---|
| Invalid games | Drop the 44 of 1,741 games GRID marks invalid. 17 of 745 series had no valid game left. |
| Broken clocks | Ignore 728 events whose game clock leaps forward by more than 10 minutes. |
| Draft undos | Replay all 461 undo events. |
| Double-counted dragons | Ignore `slayDragon`, which repeats the elemental and Elder entries. |
| Reconciliation | Epics, towers, deaths and team kills match GRID's final totals in all 1,697 games. Replayed drafts differ in 4, so we store the final draft. |
| Late feed starts | Flag five 2026 Game 1s whose feed starts late. |
| Forced gives | An optional filter drops the 645 gives with 3+ defenders already dead. The 226 contested or unclear takes with 3+ dead stay. |
| Flex picks | Require two players who were teammates in the same game, so roster replacements don't count. |
| Champion names | All 156 champions in the data map to a Data Dragon key. |

**Position gaps are real.** GRID attaches positions to game events, so a quiet stretch has none. 84.0% of replays have a gap of 10 seconds or more between stored positions, and 33.3% have one of 15 seconds or more. In a random sample of 48 series, 1,846 of 1,848 such gaps were silences in the raw feed. Positions are stored on a 5-second grid, so a marker can be up to 3 seconds off.

## API

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | Always 200: `ok`, or `degraded` while the database is missing or incomplete |
| `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/status` | Demo password gate |
| `GET /api/meta` | Teams, eras, rules, thresholds and champion icon keys |
| `GET /api/macro/summary` | Return, gold swing and response rates for two teams, plus the all-teams baseline |
| `GET /api/macro/takes` | Filtered, sorted list of objective takes, up to 100 per page |
| `GET /api/macro/takes/{take_id}` | One replay: positions, events and gold |
| `GET /api/series/matrix` | Side by pick order, one block per era |
| `GET /api/series/watchlist` | Signature picks, ban targets and flex picks |
| `GET /api/docs` | Interactive documentation |

When `DEMO_PASSWORD` is set, everything under `/api` except health and auth needs a session. That is a signed 12-hour `HttpOnly` cookie, marked `Secure` when `X-Forwarded-Proto` is `https`, or an `Authorization: Bearer <password>` header. Ten failed tries within a minute block that visitor, identified by `Fly-Client-IP`, until the minute has passed.

## Local setup and verification

You need Python 3.14, Node 24 and your own copy of the hackathon data, placed next to this repository:

```
hackathon/
├── stl-hackathon-2026-grid-starter/
└── macrodelta/
```

**Windows PowerShell**

```powershell
py -3.14 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m macrodelta.ingest        # builds macrodelta.db
.venv\Scripts\python.exe -m uvicorn backend.main:app --port 8080
```

**macOS / Linux**

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m macrodelta.ingest                # builds macrodelta.db
.venv/bin/python -m uvicorn backend.main:app --port 8080
```

**Frontend, in a second terminal**

```
cd frontend
npm ci
npm run dev
```

Open <http://localhost:5173>. Vite forwards `/api` to port 8080.

**Tests**

| Command | Covers |
|---|---|
| `.venv\Scripts\python.exe -m pytest` or `.venv/bin/python -m pytest` | 75 tests: rules, database, raw-feed anomalies, API, auth and static serving. Those that need the data are skipped without it. |
| `npm test` in `frontend/` | 13 tests: map projection, trail breaks and position gaps |

**Test the production setup on one port:** run `npm run build` in `frontend/`, start Uvicorn as above and open <http://localhost:8080>.

To reproduce our data checks, run `scripts/contest_sensitivity.py` or `scripts/inspect_data.py` with the same Python.

## Docker and Fly.io

The multi-stage `Dockerfile` builds the frontend with Node 24, then runs the API on Python 3.14 as a non-root user. `macrodelta.db` is excluded by both `.gitignore` and `.dockerignore`, so it is never in the repository or the image. It lives on a persistent volume at `/data`.

The health check returns 200 `degraded` before the database arrives, so the first deploy succeeds without it. `fly.toml` uses a `shared-cpu-1x` machine with 1 GB of memory and `auto_stop_machines = "stop"`, so wake it and turn autostop off before uploading. Then upload under a temporary name, verify it and swap it in:

```
fly sftp put macrodelta.db /data/macrodelta.db.new
fly ssh console -C "sha256sum /data/macrodelta.db.new"
fly ssh console -C "chown 10001 /data/macrodelta.db.new"
fly ssh console -C "mv /data/macrodelta.db.new /data/macrodelta.db"
```

The app picks up the new file without a restart.

## Configuration

| Variable | Read by | Default | Purpose |
|---|---|---|---|
| `DB_PATH` | API | `macrodelta.db` in the repo root (`/data/macrodelta.db` in Docker) | Database location |
| `DEMO_PASSWORD` | API | unset, so no gate | Turns on the password gate |
| `SESSION_SECRET` | API | random for each process | Signs session cookies. Set it in production, or every restart signs everyone out. |
| `STL_DATA_DIR` | Ingestion, scripts | `../stl-hackathon-2026-grid-starter` | Location of the hackathon data |

The frontend reads no environment variables. On Fly.io, the password and session secret are Fly secrets.

## Repository layout

```
macrodelta/
├── backend/             FastAPI app: auth, macro, series, meta, static serving
├── frontend/            React + TypeScript + Vite
│   └── src/             both lenses, replay map, trail and gap logic
├── macrodelta/          ingestion: feed parser, rules, database schema
├── scripts/             contest-radius study, data inspection, champion key update
├── tests/               backend and pipeline tests
├── .idea/               shared JetBrains project settings
├── AGENTS.md            project spec and guardrails
├── AI_SHOWCASE.md       how it was built with AI
├── Dockerfile           .dockerignore sits beside it
├── fly.toml             Fly.io configuration
├── requirements-dev.txt
└── LICENSE              MIT, code only
```

## Data licensing and attribution

**The [MIT License](LICENSE) covers this repository's code only.** It does not cover the match data or `macrodelta.db`, which is derived from it.

The hackathon data is proprietary and licensed only for building and judging a hackathon project, during the hackathon. It may not be redistributed or used commercially, so neither the data nor the database is in this repository. Participants build the database from their own copy, and the live demo is password-gated for judges and organizers.

- **GRID series event files:** Copyright (c) GRID eSports GmbH ("GRID") and Riot Games, Inc. All rights reserved.
- **Indexes, metadata and documentation in the data repository:** Copyright (c) 2026 Cloud9 Esports, Inc. All rights reserved.

VALORANT and League of Legends are trademarks of Riot Games, Inc. Match data is provided by GRID. This project is not endorsed by Riot Games.
