"""Phase 0 corpus inspection for the GRID League of Legends feeds.

Streams every feed listed in lol/series.csv (read-only), extracts one compact
summary per file, and writes the per-file summaries to data_cache/ (git-ignored).
The report printed at the end holds aggregate counts only.

Usage: .venv\\Scripts\\python.exe scripts\\inspect_data.py [--workers N] [--reuse]
Set STL_DATA_DIR to override the default ../stl-hackathon-2026-grid-starter.
"""

import argparse
import csv
import json
import math
import os
import statistics
import time
from collections import Counter, defaultdict
from compression import zstd
from datetime import datetime
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("STL_DATA_DIR", ROOT.parent / "stl-hackathon-2026-grid-starter"))
CACHE = ROOT / "data_cache" / "inspection.json"

DRAKES = {f"slay{n}Drake" for n in ("Cloud", "Infernal", "Mountain", "Ocean", "Hextech", "Chemtech")}
PIT_EPICS = DRAKES | {"slayElderDragon", "slayBaron", "slayRiftHerald", "slayVoidGrub",
                      "slayVoraciousAtakhan", "slayRuinousAtakhan", "slayAtakhan"}
CONTEST_RADIUS = 3000  # game units, used only to test whether contest inference is feasible
MID_GAME_START = 14 * 60
TRADE_WINDOW = 60
CLOCK_JUMP = 600  # a forward jump this large means the event carries a bogus occurredAt/clock


def read_csv(relative):
    with open(DATA_DIR / relative, newline="", encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if r.get("title", "lol") == "lol"]


def ts(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def collect_keys(node, into):
    if isinstance(node, dict):
        for key, value in node.items():
            into.add(key)
            collect_keys(value, into)
    elif isinstance(node, list):
        for value in node:
            collect_keys(value, into)


def touched_game(event):
    """The game an event belongs to: the delta names it, the state describes it."""
    delta = (event.get("seriesStateDelta") or {}).get("games") or []
    games = (event.get("seriesState") or {}).get("games") or []
    game_id = delta[0]["id"] if delta else (games[0]["id"] if len(games) == 1 else None)
    return game_id, next((g for g in games if g["id"] == game_id), None)


def scan(series_id):
    path = DATA_DIR / "lol" / f"events_{series_id}_grid.jsonl.zst"
    types, keys, effects = Counter(), set(), Counter()
    rollbacks, epics, spawns, towers, kills = [], [], [], [], []
    event_objectives = defaultdict(Counter)  # "game|team" -> objective -> completions seen as events
    snapshot_gaps = Counter()                # rounded seconds between snapshots after 14:00
    moved, compared = 0, 0
    sessions, seq_back, last_seq, full_missing_state = 0, 0, 0, 0
    finals, final, fmt = [], None, None
    ended, late_events, bad_clock, clock_back = {}, Counter(), Counter(), []
    last_clock, last_pos, last_snap = {}, {}, {}

    with zstd.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            env = json.loads(line)
            when = ts(env["occurredAt"])
            if env["sequenceNumber"] <= last_seq and env["sequenceNumber"] != 1:
                seq_back += 1
            last_seq = env["sequenceNumber"]
            for ev in env["events"]:
                kind = ev["type"]
                types[kind] += 1
                if kind == "grid-started-feed":
                    sessions += 1
                    if final:
                        finals.append(final)
                    final = None
                state = ev.get("seriesState")
                if ev.get("includesFullState"):
                    if state:
                        final = state
                    else:
                        full_missing_state += 1
                gid, game = touched_game(ev)
                clock = ((game or {}).get("clock") or {}).get("currentSeconds")
                actor, target = ev["actor"], ev["target"]
                astate = actor.get("state") or {}
                tstate = target.get("state") or {}

                if ev["action"].startswith("!"):
                    if kind != "player-!purchased-item":
                        rollbacks.append([kind, gid, clock, env["occurredAt"], target.get("id")])
                    continue
                if kind == "series-ended-game":
                    ended[target["id"]] = when
                elif gid in ended and when > ended[gid] + 5:
                    late_events[kind] += 1
                    continue
                if gid and clock is not None:
                    before = last_clock.get(gid)
                    if before is not None and clock - before > CLOCK_JUMP:
                        bad_clock[kind] += 1
                        continue
                    if before is not None and before > 60 and clock < before - 2:
                        clock_back.append([gid, before, clock, kind])
                    last_clock[gid] = clock

                pos = {}
                for team in (game or {}).get("teams") or []:
                    for p in team.get("players") or []:
                        if p.get("position"):
                            pos[p["id"]] = (p["position"]["x"], p["position"]["y"], team["id"])
                if len(pos) >= 10 and clock is not None:
                    prev = last_snap.get(gid)
                    if prev is None or clock > prev:
                        if prev is not None and clock >= MID_GAME_START:
                            snapshot_gaps[clock - prev] += 1
                        if prev is not None:
                            old = last_pos[gid]
                            moved += sum(old.get(k) != v for k, v in pos.items())
                            compared += len(pos)
                        last_snap[gid], last_pos[gid] = clock, pos

                action_target = target["type"]
                if ev["action"] == "completed":
                    team_id = astate.get("teamId") or (actor["id"] if actor["type"] == "team" else None)
                    event_objectives[f"{gid}|{team_id}"][action_target] += 1
                    if action_target in PIT_EPICS or "takhan" in action_target:
                        here = (astate.get("game") or {}).get("position")
                        near = None
                        if here and len(pos) >= 10:
                            near = [0, 0]
                            for x, y, tid in pos.values():
                                if math.hypot(x - here["x"], y - here["y"]) <= CONTEST_RADIUS:
                                    near[tid != team_id] += 1
                        epics.append([action_target, gid, team_id, clock, here and [here["x"], here["y"]], len(pos), near])
                elif kind.endswith("-destroyed-tower"):
                    here = (astate.get("game") or {}).get("position")
                    team_id = astate.get("teamId") or actor["id"]
                    towers.append([gid, actor["type"], target["id"], clock, bool(here), team_id, len(pos)])
                elif kind == "player-killed-player":
                    kills.append([gid, clock, bool((tstate.get("game") or {}).get("position")), astate.get("teamId"), len(pos)])
                elif ev["action"] == "respawned" and "TierNPC" in action_target:
                    spawns.append([target["id"], gid, clock])
                elif kind == "player-acquired-statusEffect":
                    effects[tstate.get("name")] += 1
                elif kind == "tournament-started-series":
                    fmt = tstate.get("format")
                if types[kind] == 1:
                    collect_keys(actor, keys)
                    collect_keys(target, keys)
    if final:
        finals.append(final)

    games = []
    for n, state in enumerate(finals, 1):
        collect_keys(state, keys)
        for g in state.get("games", []):
            side = {t["id"]: t["side"] for t in g["teams"]}
            games.append({
                "session": n, "id": g["id"], "number": g["sequenceNumber"], "patch": (g.get("titleVersion") or {}).get("name"),
                "started_at": g.get("startedAt"), "finished": g.get("finished"), "seconds": (g.get("clock") or {}).get("currentSeconds"),
                "bounds": (g.get("map") or {}).get("bounds"), "forfeited": g.get("forfeited"),
                "roles": sum(bool(p.get("roles")) for t in g["teams"] for p in t["players"]),
                "structures": [[s["id"], s["type"], bool(s.get("position"))] for s in g.get("structures", [])],
                "npcs": [[s["id"], s["type"], s.get("position")] for s in g.get("nonPlayerCharacters", [])],
                "teams": [{"id": t["id"], "side": t["side"], "won": t["won"], "baron_power_plays": len(t.get("baronPowerPlays") or []),
                           "objectives": {o["type"]: o["completionCount"] for o in t["objectives"]}} for t in g["teams"]],
                "draft": [[a["sequenceNumber"], a["type"], side.get(a["drafter"]["id"]), a["drafter"]["id"], a["draftable"]["name"]]
                          for a in sorted(g.get("draftActions", []), key=lambda a: int(a["sequenceNumber"]))],
            })
    return {
        "series_id": series_id, "format": fmt or (finals[-1].get("format") if finals else None), "sessions": sessions,
        "valid": [s.get("valid") for s in finals], "series_draft_actions": sum(len(s.get("draftActions") or []) for s in finals),
        "types": types, "keys": sorted(keys), "effects": effects, "rollbacks": rollbacks, "epics": epics, "spawns": spawns,
        "towers": towers, "kills": kills, "event_objectives": event_objectives, "snapshot_gaps": snapshot_gaps,
        "moved": moved, "compared": compared, "seq_back": seq_back, "full_missing_state": full_missing_state,
        "late_events": late_events, "clock_back": clock_back, "bad_clock": bad_clock, "games": games,
    }


def pct(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))] if values else None


def mmss(seconds):
    return "-" if seconds is None else f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def section(title):
    print(f"\n=== {title} ===")


def report(rows):
    index = {s["series_id"]: s for s in read_csv("lol/series.csv")}
    year_of = {sid: s["scheduled_start"][:4] for sid, s in index.items()}
    ok = [(r, g) for r in rows for g in r["games"] if r["valid"][g["session"] - 1] and g["finished"]]
    meta = {g["id"]: (year_of[r["series_id"]], g["patch"]) for r, g in ok}
    version = lambda p: tuple(int(x) for x in p.split("."))

    section("Games")
    csv_games = read_csv("meta/games.csv")
    table = defaultdict(Counter)
    for g in csv_games:
        table[index[g["series_id"]]["event"]][g["session_valid"]] += 1
    for event, c in table.items():
        n = sum(s["event"] == event for s in index.values())
        print(f"{event:52} series={n:3} valid={c['True']:3} invalid={c['False']:2}")
    totals = Counter((year_of[g["series_id"]], g["session_valid"]) for g in csv_games)
    print("totals", dict(totals), "| usable from feeds:", len(ok))
    print("formats", dict(Counter((year_of[r["series_id"]], r["format"]) for r in rows)))

    section("Event types by year (count, files)")
    counts, files = defaultdict(Counter), defaultdict(Counter)
    for r in rows:
        for t, n in r["types"].items():
            counts[t][year_of[r["series_id"]]] += n
            files[t][year_of[r["series_id"]]] += 1
    for t in sorted(counts):
        print(f"{t:46} 2025={counts[t]['2025']:7} ({files[t]['2025']:3})  2026={counts[t]['2026']:7} ({files[t]['2026']:3})")

    section("Objective names in final states: year -> total completionCount, patch range")
    totals, patches = defaultdict(Counter), defaultdict(set)
    for r, g in ok:
        for t in g["teams"]:
            for name, n in t["objectives"].items():
                totals[name][meta[g["id"]][0]] += n
                patches[name].add(g["patch"])
    for name in sorted(totals):
        ps = sorted(patches[name], key=version)
        print(f"{name:32} 2025={totals[name]['2025']:7} 2026={totals[name]['2026']:7} patches {ps[0]}..{ps[-1]} ({len(ps)})")

    section("completionCount vs completed events (valid games)")
    diff, total = Counter(), Counter()
    for r, g in ok:
        for t in g["teams"]:
            seen = r["event_objectives"].get(f"{g['id']}|{t['id']}", {})
            for name in set(t["objectives"]) | set(seen):
                total[name] += 1
                if t["objectives"].get(name, 0) != seen.get(name, 0):
                    diff[name] += 1
    print({k: f"{v}/{total[k]}" for k, v in diff.most_common()})

    section("slayDragon vs elemental + elder")
    rel = Counter()
    for r, g in ok:
        for t in g["teams"]:
            o = t["objectives"]
            elem, elder = sum(o.get(d, 0) for d in DRAKES), o.get("slayElderDragon", 0)
            agg = o.get("slayDragon")
            label = "no slayDragon" if agg is None else "=elemental+elder" if agg == elem + elder else "=elemental" if agg == elem else "mismatch"
            rel[(meta[g["id"]][0], label if elem + elder or agg else "no dragons")] += 1
    print(dict(rel))

    section("First spawn and first take by patch (median / min)")
    first = defaultdict(lambda: defaultdict(list))
    for r in rows:
        best = {}
        for name, gid, clock in r["spawns"]:
            if gid in meta and clock is not None:
                best.setdefault(("spawn " + name, gid), clock)
        for name, gid, _, clock, *_ in r["epics"]:
            if gid in meta and clock is not None:
                best.setdefault((name, gid), clock)
        for (name, gid), clock in best.items():
            first[name][meta[gid][1]].append(clock)
    for name in sorted(first):
        if any(w in name for w in ("Scuttler",)):
            continue
        print(name, {p: f"{mmss(statistics.median(v))}/{mmss(min(v))} n={len(v)}" for p, v in sorted(first[name].items(), key=lambda kv: version(kv[0]))})

    section("Coordinates at objective events (valid games)")
    epic = defaultdict(list)
    for r in rows:
        for e in r["epics"]:
            if e[1] in meta:
                epic[(meta[e[1]][0], e[0])].append(e)
    for key in sorted(epic):
        es = epic[key]
        near = [e[6] for e in es if e[6]]
        xs, ys = [e[4][0] for e in es if e[4]], [e[4][1] for e in es if e[4]]
        print(key, f"n={len(es)} killer_xy={len(xs)} all10_xy={sum(e[5] >= 10 for e in es)}",
              f"median_xy=({statistics.median(xs):.0f},{statistics.median(ys):.0f})" if xs else "",
              f"enemies<= {CONTEST_RADIUS}u: {dict(sorted(Counter(n[1] for n in near).items()))}")
    for label in ("towers", "kills"):
        for year in ("2025", "2026"):
            es = [e for r in rows for e in r[label] if e[0] in meta and meta[e[0]][0] == year]
            flag = 4 if label == "towers" else 2
            print(label, year, f"n={len(es)} actor/victim_xy={sum(e[flag] for e in es)} all10_xy={sum(e[-1] >= 10 for e in es)}",
                  dict(Counter(e[1] for e in es)) if label == "towers" else "")

    section("Position snapshot density after 14:00")
    for year in ("2025", "2026"):
        gaps, moved, compared = Counter(), 0, 0
        for r in rows:
            if year_of[r["series_id"]] == year:
                gaps.update({int(k): v for k, v in r["snapshot_gaps"].items()})
                moved, compared = moved + r["moved"], compared + r["compared"]
        flat = sorted(gaps.elements())
        span = sum(k * v for k, v in gaps.items())
        print(year, f"snapshots={len(flat)} gap p50={pct(flat, .5)}s p90={pct(flat, .9)}s p99={pct(flat, .99)}s max={flat[-1]}s",
              "share of time inside gaps >10s: %.1f%%" % (100 * sum(k * v for k, v in gaps.items() if k > 10) / span),
              ">30s: %.1f%%" % (100 * sum(k * v for k, v in gaps.items() if k > 30) / span),
              "player coords changed between snapshots: %.1f%%" % (100 * moved / compared))

    section("Trade-window feasibility: takes from 14:00, what the other team got within +/-60s")
    yields, per_game = defaultdict(Counter), defaultdict(Counter)
    for r in rows:
        for name, gid, team, clock, _, _, near in r["epics"]:
            if gid not in meta:
                continue
            year = meta[gid][0]
            family = "drake" if name in DRAKES else "atakhan" if "takhan" in name else name[4:]
            per_game[family][meta[gid][1]] += 1
            if clock < MID_GAME_START:
                continue
            window = lambda c: abs(c - clock) <= TRADE_WINDOW
            tower = any(t[0] == gid and t[5] != team and window(t[3]) for t in r["towers"])
            epic_ = any(e[1] == gid and e[2] != team and window(e[3]) for e in r["epics"])
            kill = any(k[0] == gid and k[3] != team and window(k[1]) for k in r["kills"])
            c = yields[(year, family)]
            c["n"] += 1
            c["tower"] += tower
            c["epic"] += epic_
            c["kill"] += kill
            c["tower or epic"] += tower or epic_
            c["uncontested (0-1 enemies near)"] += near[1] <= 1
    for key in sorted(yields):
        print(key, dict(yields[key]))
    games_by_patch = Counter(p for _, p in meta.values())
    for family in ("VoidGrub", "drake", "Baron"):
        print(family, "per game by patch", {p: round(per_game[family][p] / games_by_patch[p], 2) for p in sorted(games_by_patch, key=version)})

    section("Draft and side")
    print("draft length", dict(Counter((meta[g["id"]][0], len(g["draft"])) for _, g in ok)))
    print("series-level draftActions", sum(r["series_draft_actions"] for r in rows), "| players with roles", sum(g["roles"] for _, g in ok))
    combo, by_event, wins = Counter(), defaultdict(Counter), Counter()
    order_shapes, reuse = Counter(), defaultdict(Counter)
    for r, g in ok:
        event = index[r["series_id"]]["event"]
        year = meta[g["id"]][0]
        ban = next((a[2] for a in g["draft"] if a[1] == "ban"), None)
        pick = next((a[2] for a in g["draft"] if a[1] == "pick"), None)
        combo[(year, f"firstban={ban}", f"firstpick={pick}")] += 1
        by_event[event][f"G{g['number']} fp={pick}" if year == "2026" else f"fp={pick}"] += 1
        winner = next((t["side"] for t in g["teams"] if t["won"]), None)
        wins[(year, f"fp={pick}", f"winner={winner}")] += 1
        order_shapes[(year, "".join(("F" if a[2] == pick else "S") + a[1][0] for a in g["draft"]))] += 1
    print("first ban/pick side", dict(combo))
    for event, c in by_event.items():
        print(f"  {event:52}", dict(sorted(c.items())))
    print("wins", dict(wins))
    print("short drafts", [(r["series_id"], g["number"], len(g["draft"]), "missing", sorted(set(range(1, 21)) - {int(a[0]) for a in g["draft"]})) for r, g in ok if len(g["draft"]) != 20])
    print("draft order shapes (F=first-pick team)", order_shapes.most_common(8))
    prior = Counter()
    for r in rows:
        games = sorted((g for g in r["games"] if g["id"] in meta), key=lambda g: g["number"])
        used = set()
        for i, g in enumerate(games):
            picks = {a[4] for a in g["draft"] if a[1] == "pick"}
            if i:
                reuse[index[r["series_id"]]["event"]]["repeat" if picks & used else "no repeat"] += 1
                loser = next((t["id"] for t in games[i - 1]["teams"] if not t["won"]), None)
                pick = next((a for a in g["draft"] if a[1] == "pick"), None)
                side = next((t["side"] for t in g["teams"] if t["id"] == loser), None)
                if pick and g["number"] == games[i - 1]["number"] + 1:
                    prior[(index[r["series_id"]]["event"] if meta[g["id"]][0] == "2026" else "2025 all", f"prev loser side={side}", "FP" if pick[3] == loser else "SP")] += 1
            used |= picks
    for key, n in sorted(prior.items()):
        print("  previous loser:", key, n)
    print("champion reuse within series", {k: dict(v) for k, v in reuse.items()})
    keys = set().union(*(r["keys"] for r in rows))
    print("keys hinting at selection:", sorted(k for k in keys if any(w in k.lower() for w in ("select", "order", "choice", "priority", "first", "draft", "coin"))))
    print("all keys:", sorted(k for k in keys if "-" not in k))

    section("Anomalies")
    print("rollbacks", dict(Counter(x[0] for r in rows for x in r["rollbacks"])))
    for r in rows:
        for x in r["rollbacks"]:
            if x[0] == "series-!started-game":
                print("  ", r["series_id"], x, "still in final:", x[4] in {g["id"] for g in r["games"]})
    print("multi-session", [r["series_id"] for r in rows if r["sessions"] > 1])
    print("no grid-started-feed", [r["series_id"] for r in rows if r["sessions"] == 0])
    print("sequence number goes backwards", sum(r["seq_back"] for r in rows))
    bad = Counter()
    for r in rows:
        bad.update(r["bad_clock"])
    print("events with bogus clock jump", dict(bad), "files", {y: sum(bool(r["bad_clock"]) for r in rows if year_of[r["series_id"]] == y) for y in ("2025", "2026")})
    print("full-state flag but no seriesState", sum(r["full_missing_state"] for r in rows))
    print("clock moved backwards", {r["series_id"]: r["clock_back"] for r in rows if r["clock_back"]})
    late = Counter()
    for r in rows:
        late.update(r["late_events"])
    print("events >5s after their game ended", dict(late.most_common()), "files", sum(bool(r["late_events"]) for r in rows))
    print("status effects", {y: dict(sum((Counter(r["effects"]) for r in rows if year_of[r["series_id"]] == y), Counter())) for y in ("2025", "2026")})
    print("baronPowerPlays entries", dict(Counter((meta[g["id"]][0], sum(t["baron_power_plays"] for t in g["teams"]) > 0) for _, g in ok)))
    print("map bounds", dict(Counter((meta[g["id"]][0], json.dumps(g["bounds"])) for _, g in ok)))
    print("structures/game", dict(Counter((meta[g["id"]][0], len(g["structures"]), sum(s[2] for s in g["structures"])) for _, g in ok)))
    print("structure ids", sorted({s[0] for _, g in ok for s in g["structures"]}))
    print("npc ids", {y: dict(Counter(n[0] for _, g in ok if meta[g["id"]][0] == y for n in g["npcs"])) for y in ("2025", "2026")})
    by_csv = {g["game_id"]: g for g in csv_games}
    print("winner mismatches vs games.csv", sum(next((t["id"] for t in g["teams"] if t["won"]), "") != by_csv[g["id"]]["winner_team_id"] for _, g in ok))
    print("forfeited", [r["series_id"] for r, g in ok if g["forfeited"]])
    secs = [g["seconds"] for _, g in ok if g["seconds"]]
    print("game length", {q: mmss(pct(secs, q)) for q in (0, .05, .5, .95, .999)}, "under 14:00:", sum(s < MID_GAME_START for s in secs))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 4))
    parser.add_argument("--reuse", action="store_true", help="report from the cached scan")
    args = parser.parse_args()
    if not args.reuse:
        start = time.time()
        ids = [s["series_id"] for s in read_csv("lol/series.csv")]
        with Pool(args.workers) as pool:
            rows = pool.map(scan, ids, chunksize=2)
        CACHE.parent.mkdir(exist_ok=True)
        CACHE.write_text(json.dumps(rows), encoding="utf-8")
        print(f"scanned {len(rows)} feeds in {time.time() - start:.0f}s")
    report(json.loads(CACHE.read_text(encoding="utf-8")))


if __name__ == "__main__":
    main()
