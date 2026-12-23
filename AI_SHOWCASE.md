# How MacroDelta was built with AI

An entry for the **Best AI-Powered Workflow Story** bonus category. The app itself is described in the [README](README.md).

## Starting point

I'm a solo builder, and I picked up Python in November 2026. MacroDelta is my second entry in this hackathon, for Category 2 (League of Legends). It reuses the phased workflow I learned on my first, TacVector, with a separate codebase and design.

AI agents can produce a good-looking interface quickly. The harder goal was a tool a coach could trust: every rate shows its sample size, guesses are labeled as guesses, and missing data is shown as missing.

## Who did what

| Tool | Role |
|---|---|
| **PyCharm + JetBrains Air (Claude)** | Data pipeline, SQLite schema, contest-radius study, FastAPI backend, `pytest` |
| **WebStorm + JetBrains Air (Claude)** | React, TypeScript and SVG frontend, browser checks, Docker and Fly.io preparation, docs |
| **Gemini** | Planning and review: phased prompts, a second opinion on statistics, reading Claude's reports before I committed, Windows and Fly.io troubleshooting |
| **Me** | Scope, approvals, testing the live site, every commit and deploy |

Two things kept this under control:

- **Shared context.** [AGENTS.md](AGENTS.md) holds the data rules, security rules and scope, so they didn't depend on a chat history.
- **Stop gates.** Each phase prompt ended with an instruction to stop. Claude ran the tests, checked results against the real data and reported. I reviewed that with Gemini, then committed and opened the next phase.

## Where checking changed the result

**1. A contest radius that was too wide.** Claude first proposed counting defenders within 3,000 units of the pit. Reviewing that plan, I worried it would sweep up players who were just laning and asked for a sensitivity study before any data was stored. [The script](scripts/contest_sensitivity.py) compares each radius with an independent sign of a fight, a kill near the pit. At 2,000 units, 61.9% of labeled contests had one. At 3,000, only 48.8% did. MacroDelta uses 2,000.

**2. Seasons that don't compare.** Patch 26.1 put plates on every lane turret, which inflates any "got something back" rate in 2026. The headline is therefore `major_return`, which counts only epics, inhibitors and towers. The app keeps 2025 and 2026 apart, and 2025 can be split at patch 15.9. In all 1,253 games from 2025 the Blue team also picked first, so the app shows side results only and says why.

**3. Flex picks that weren't.** An early version tagged a champion as a flex pick if two players on a team had used it. Checking Cloud9's output, Claude found it was tagging replacements: Zven and Tactical both played Ezreal in 2026, and APA and Loki both played Orianna, but neither pair ever shared a line-up. The tag now requires teammates in the same game, and [a test](tests/test_api_data.py) guards it. I then asked for split stints to be spelled out, so the watchlist names each player and their months.

**4. Free objectives and lost fights.** A team with three players dead can't contest a dragon, so coaches may want to filter those out. But dropping every take with 3+ dead would also remove real fights. The filter removes only the 645 uncontested gives and keeps the 226 contested or unclear takes.

**5. The replay that froze.** Testing the live site, I saw all ten champions stop from -55s to -35s in the opening replay (take 15618) while the clock kept running.

- **Diagnose first.** I told Claude not to edit anything. It traced the stall from the player to the database to the raw GRID file, where two consecutive lines are 23 seconds apart. GRID attaches positions to game events, and none were logged in that stretch.
- **Measure it.** 84.0% of replays have a gap of 10 seconds or more. In a one-off check of 48 random series (not committed), 1,846 of 1,848 such gaps were silences in the raw feed.
- **Fix it honestly.** Gliding icons across the gap would have looked smooth and been invented. Instead the timeline hatches the gap, icons turn faded and dashed, a note says positions are missing or the game had ended, and playback speeds through. [The logic](frontend/src/trails.ts) has its own tests, and the database didn't need rebuilding.

**6. Deployment friction.** I have no local Docker, so Fly.io builds the image remotely. The frontend used the Node 24 runtime bundled with WebStorm, with nothing machine-specific in the repo. Running behind Fly's proxy also shaped the code:

- Login limits use `Fly-Client-IP`, so one visitor's failed tries don't lock out everyone.
- Cookies are marked `Secure` based on `X-Forwarded-Proto`.
- `SESSION_SECRET` keeps people signed in when the server sleeps and restarts.
- `/api/health` returns 200 `degraded` until the database is in place, so the first deploy can succeed without it.

## What we left out

- **Map and chart libraries.** The replay is plain SVG. React and React DOM are the only runtime dependencies, at about 82 kB of gzipped JavaScript.
- **A finer position grid.** Positions are stored every 5 seconds, which sometimes repeats one and causes a short stall. Fixing it means rebuilding and re-uploading the database, so it waits until after judging.
- **Signing out with every tab.** A signed 12-hour cookie lets judges open bookmarks in a new tab without logging in again.

## What I learned

- **Small phases made a newer language manageable.** I could review one layer at a time instead of a finished app I didn't understand.
- **"Diagnose only" is a powerful prompt.** Without it, the likely fix for the frozen replay was smooth, fake movement.
- **Agents sound equally sure when they're wrong.** The 3,000-unit radius and the first flex rule were both reasonable ideas. Only real data showed the problem.
- **Tests pass on what you thought of.** They were green while the replay looked broken. It took a person watching it to notice.

## Verification snapshot

| Check | Result |
|---|---|
| Backend tests (`pytest`) | 75 passing |
| Frontend tests (`npm test`) | 13 passing |
| Database | 36.9 MB: 1,697 games, 15,836 objective takes |
| JavaScript | About 82 kB gzipped |

| Commit | Milestone |
|---|---|
| `7d6d7d1` | Phase 0: repo baseline, `AGENTS.md`, data inspection |
| `34b25ae` | Phase 1: ingestion pipeline and tests |
| `4123421` | Phase 2: read-only API, auth gate and tests |
| `ceda69f` | Phase 3: frontend, replay map and First Selection prep |
| `b49e921` | Phase 4: Docker, proxy and auth configuration, `fly.toml` |
| `5ba3413` | Position gaps marked, explained and fast-forwarded |
