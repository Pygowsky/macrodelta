# MacroDelta — Project Spec & Guardrails

## Goal
Build **MacroDelta** for Category 2 (League of Legends) of the Cloud9 x JetBrains Hackathon: a lightweight coaching platform combining **mid/late-game objective trade scouting** with **2026 First Selection series prep**.

It is a completely separate project from `../tacvector` (do not copy or reskin TacVector's UI layout or copy raw data files).

## Environment & Stack
- OS: Windows, Python `3.14.x` inside `.venv` (`.venv\Scripts\python.exe`). Use stdlib `compression.zstd` instead of third-party zstd binaries.
- Raw GRID data lives **outside** this repo at `../stl-hackathon-2026-grid-starter` (`lol/` and `meta/`). Never modify, copy, or commit raw feeds.
- Backend: Python + FastAPI + Uvicorn + lightweight SQLite (`macrodelta.db`, pre-aggregated tables only).
- Frontend: React + TypeScript + Vite (built in WebStorm).
- Hosting: Docker + Fly.io, gated behind `DEMO_PASSWORD`.

## Hard Repo & Security Rules
- `.gitignore` must exclude: `stl-hackathon-2026-grid-starter/`, `*.zst`, `*.jsonl`, `*.parquet`, `*.sqlite`, `*.duckdb`, `*.db`, `data_cache/`, `.env`, `__pycache__/`, `.venv/`, `node_modules/`, `dist/`.
- Never commit `.github/workflows/fly-deploy.yml`.
- Keep an MIT `LICENSE` at repo root and a clean `README.md`.
- Keep `DEMO_PASSWORD` strictly in env vars / Fly secrets, never in source code or docs.

## GRID LoL Data Hygiene Rules (Verify During Inspection)
- Filter valid games using `session_valid` in `meta/games.csv`.
- Join entities on string IDs.
- Reconstruct state by merging `includesFullState` snapshots and partial deltas, and handle/reverse `!` rollback/undo events (e.g., `player-! purchased-item`, `series-! started-game`).
- Do not double-count `slayDragon` totals alongside elemental `*Drake` entries.
- Do not treat `team.damagePerMinute` as champion-only damage (it includes minions, monsters, and structures).
- Check `game.team.objectives[].completionCount` for objective totals.
- Always display sample size (`n=...`) on every stat readout and clearly mark inferred vs. explicit fields.

## Product Scope (Two-Lens Design)
1. **Lens 1 — Objective Trade & Mid/Late Macro Timeline (14:00 -> Nexus)**
   - Cross-map trade ledger: when a team gives up Dragon, Voidgrubs, Herald, or Baron, record what they got within a ±60s window (towers, opposite-side objectives, kill swings, gold delta).
   - Summoner's Rift event-window map anchored to whatever `{x, y}` density the actual dataset supports (verify before choosing continuous trails vs. event clusters).
   - **Contest vs. Give** toggle and Self-Scout / Opponent Scout cards.
   - Explicit **`2025 Rules` / `2026 Rules`** era split (Patch 26.1 removed Atakhan, Blood Roses, and Feats of Strength; restored First Blood +100g / First Turret +300g; moved Baron back from 25m to 20m; added Role Quests).
2. **Lens 2 — 2026 "First Selection" Series Prep Matrix**
   - Decouples Blue/Red map side from First/Second pick order (plus optional Dual Selection toggle), noting transparently where 2025 games confounded Blue side with First Pick.
   - Compares observed Blue/Red macro edges, objective contest rates, and Game 1 vs. deeper-series shifts for the selected opponent and format (Bo1/Bo3/Bo5).
   - Lean **Signature & Ban-Out Watchlist** (not a full 20-slot Fearless Draft pick/ban simulator).
   - Visual assets: champion icons from Data Dragon or CommunityDragon.

## Deployment Reliability Rules
- Do **not** raise a fatal `RuntimeError` inside FastAPI `lifespan` if `macrodelta.db` is missing on startup. Serve `/api/health` in degraded mode (reporting DB status) so Fly.io containers stay reachable during initial uploads.
- Keep `macrodelta.db` lightweight (pre-aggregated objective/draft/era tables) so Fly.io cold starts stay fast.

## Working Style
- Build in small, verifiable phases. Run tests/checks using `.venv\Scripts\python.exe` after each phase and summarize results plainly before moving on.