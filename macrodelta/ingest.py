"""Build macrodelta.db from the raw feeds.

Usage: .venv\\Scripts\\python.exe -m macrodelta.ingest [--out macrodelta.db] [--workers N]
"""

import argparse
import csv
import json
import os
import sqlite3
import time
from collections import Counter
from datetime import datetime, timezone
from multiprocessing import Pool
from pathlib import Path

from . import rules
from .feed import DATA_DIR, ROOT, parse_series


def read_csv(relative):
    with open(DATA_DIR / relative, newline="", encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if r.get("title", "lol") == "lol"]


def league(event):
    return event.split(" - ")[0]


def insert(db, table, rows):
    rows = list(rows)
    if rows:
        db.executemany(f"INSERT INTO {table} VALUES ({','.join('?' * len(rows[0]))})", rows)


def load(db, index, names, results):
    take_id, used = 0, set()
    for r in results:
        if not r["games"]:
            continue
        s = index[r["series_id"]]
        insert(db, "series", [(r["series_id"], s["event"], s["stage"], league(s["event"]), r["format"], s["scheduled_start"])])
        for g in r["games"]:
            gid = g["game_id"]
            used |= {g["blue"], g["red"]}
            sub = rules.sub_era(g["patch"])
            insert(db, "games", [(gid, r["series_id"], g["game_no"], g["patch"], int(sub[:4]), sub, g["duration"], g["blue"], g["red"],
                                  g["winner"], g["first_pick"], g["prev_loser"], int(len(g["draft"]) == 20), g["events_complete"])])
            insert(db, "game_players", ((gid, *p) for p in g["players"]))
            insert(db, "draft_actions", ((gid, *a) for a in g["draft"]))
            insert(db, "gold_timeline", ((gid, *x) for x in g["gold"]))
            for t in g["takes"]:
                take_id += 1
                w = t["window"]
                insert(db, "objective_takes", [(take_id, gid, t["clock"], t["start"], t["family"], t["subtype"], t["count"], t["team"],
                                                *t["pit"], t["allies"], t["enemies"][2000], t["enemies"][3000], t["dead"], t["contest"], t["gold"])])
                insert(db, "trade_windows", [(take_id, w["other"], w["towers"], w["plates"], w["inhibitors"], w["epics"],
                                              w["conceding_kills"], w["taking_kills"], w["delta"], w["truncated"], w["class"])])
                insert(db, "window_events", ((take_id, *e) for e in t["events"]))
                insert(db, "window_positions", ((take_id, *p) for p in t["positions"]))
    insert(db, "teams", ((t, names[t]) for t in sorted(used)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "macrodelta.db")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 4))
    args = parser.parse_args()
    start = time.time()

    index = {s["series_id"]: s for s in read_csv("lol/series.csv")}
    names = {t["team_id"]: t["name"] for t in read_csv("meta/teams.csv")}
    with Pool(args.workers) as pool:
        results = pool.map(parse_series, sorted(index), chunksize=2)
    parsed = time.time()

    building = args.out.with_name(args.out.stem + ".building.db")
    building.unlink(missing_ok=True)
    db = sqlite3.connect(building)
    db.executescript((Path(__file__).parent / "schema.sql").read_text(encoding="utf-8"))
    load(db, index, names, results)
    db.executescript("""
        CREATE INDEX takes_by_game ON objective_takes (game_id, clock_s);
        CREATE INDEX games_by_blue ON games (blue_team_id, era);
        CREATE INDEX games_by_red ON games (red_team_id, era);
        CREATE INDEX players_by_id ON game_players (player_id);
    """)

    tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    counts = {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables if t != "build_info"}
    issues = Counter(i for r in results for g in r["games"] for i in set(g["checks"]))
    dropped = sum((r["dropped_all"] for r in results), Counter())
    info = {
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "row_counts": counts,
        "contest_rule": rules.CONTEST_RULE, "contest_radius": rules.CONTEST_RADIUS, "contest_window_s": rules.CONTEST_WINDOW_S,
        "give_max_enemies": rules.GIVE_MAX_ENEMIES, "contest_min_enemies": rules.CONTEST_MIN_ENEMIES,
        "trade_rule": rules.TRADE_RULE, "trade_window_s": rules.TRADE_WINDOW_S,
        "grub_group_gap_s": rules.GRUB_GROUP_GAP_S,
        "gold_sign": "objective_takes.gold_diff and gold_diff_delta_60s: taking minus conceding. gold_timeline.gold_diff: blue minus red.",
        "plate_names": "2026 plate names are lane plus turret depth: 1 outer, 2 inner, 3 inhibitor. 2025 has outer plates only.",
        "prev_loser_note": "INFERRED CONTEXT. The loser of the previous game; the feed never records who held First Selection.",
        "slay_dragon_note": "slayDragon is ignored; it duplicates the elemental and Elder entries.",
        "bogus_clock_events_dropped": dropped, "draft_undos_replayed": sum(r["draft_undos_all"] for r in results),
        "reconciliation_mismatches": issues,
    }
    insert(db, "build_info", ((k, v if isinstance(v, str) else json.dumps(v)) for k, v in info.items()))
    db.commit()
    db.execute("VACUUM")
    db.close()
    os.replace(building, args.out)
    print(f"parsed in {parsed - start:.0f}s, wrote {args.out.name} ({args.out.stat().st_size / 1e6:.1f} MB) in {time.time() - parsed:.0f}s")
    print("rows", json.dumps(counts))
    print("dropped", sum(dropped.values()), dict(dropped), "| draft undos", info["draft_undos_replayed"], "| mismatches", dict(issues))
    print("mismatched games", [(r["series_id"], g["game_no"], sorted(set(g["checks"]))) for r in results for g in r["games"] if g["checks"]][:30])


if __name__ == "__main__":
    main()
