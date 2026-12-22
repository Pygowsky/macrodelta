"""How do radius and lookback change the Give / Unclear / Contest split? Reads raw feeds, writes nothing.

Usage: .venv\\Scripts\\python.exe scripts\\contest_sensitivity.py

"Fight" is an independent yardstick: a kill within 3,500 units of the pit from T-20s to T+10s.
"In lane" asks the laner question directly: of the enemies counted only because the radius grew from
2,000 to 3,000, how many stayed within 900 units of a lane centreline for the whole lookback?
"""

import csv
import math
import os
import sys
from bisect import bisect_right
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from macrodelta import rules  # noqa: E402
from macrodelta.feed import DATA_DIR, group_takes, near_players, read_feed  # noqa: E402

RADII, WINDOWS = (1800, 2000, 2400, 3000), (10, 15)
LANES = [[(1500, 1500), (13300, 13300)],
         [(1700, 1250), (10500, 1100), (12500, 2300), (13700, 4500), (13600, 13000)],
         [(1250, 1700), (1000, 10500), (2300, 12500), (4400, 13800), (13000, 13600)]]


def lane_distance(p):
    best = math.inf
    for lane in LANES:
        for (ax, ay), (bx, by) in zip(lane, lane[1:]):
            dx, dy = bx - ax, by - ay
            t = max(0, min(1, ((p[0] - ax) * dx + (p[1] - ay) * dy) / (dx * dx + dy * dy)))
            best = min(best, math.dist(p, (ax + t * dx, ay + t * dy)))
    return best


def measure(series_id):
    finals, logs, _ = read_feed(series_id)
    out, turrets = [], []
    for state in finals:
        if not state.get("valid"):
            continue
        for g in state["games"]:
            if not g["finished"]:
                continue
            log, era = logs[g["id"]], "2026" if g["titleVersion"]["name"].startswith("16") else "2025"
            turrets = turrets or [(s["id"], s["position"]["x"], s["position"]["y"]) for s in g["structures"] if "turret" in s["id"]]
            clocks = [s[0] for s in log.snaps]
            team = {t["id"]: [p["id"] for p in t["players"]] for t in g["teams"]}
            for take in group_takes(log.epics):
                enemy = next(v for k, v in team.items() if k != take["team"])
                c, pit = take["clock"], take["pit"]
                sets = {(r, w): near_players(log.snaps, clocks, enemy, pit, c, r, w) for r in RADII for w in WINDOWS}
                ring = sets[3000, 15] - sets[2000, 15]
                span = log.snaps[bisect_right(clocks, c - 16):bisect_right(clocks, c)]
                in_lane = sum(all(lane_distance(s[1][p]) <= 900 for s in span) for p in ring)
                fight = any(-20 <= k[0] - c <= 10 and k[3] is not None and math.dist(k[3:5], pit) <= 3500 for k in log.kills)
                dead = sum(p in span[-1][3] for p in enemy)
                out.append((era, take["family"], c >= 840, {k: len(v) for k, v in sets.items()}, len(ring), in_lane, fight, dead))
    return out, turrets


def main():
    with open(DATA_DIR / "lol" / "series.csv", newline="", encoding="utf-8") as f:
        ids = [r["series_id"] for r in csv.DictReader(f)]
    with Pool(max(1, (os.cpu_count() or 2) - 4)) as pool:
        parts = pool.map(measure, ids, chunksize=2)
    takes = [t for p in parts for t in p[0]]
    share = lambda n, d: f"{100 * n / d:5.1f}%" if d else "    -"

    print("Distance from pit to nearest outer turret")
    for name, pit in (("dragon", rules.DRAGON_PIT), ("baron", rules.BARON_PIT), ("atakhan top", rules.ATAKHAN_PITS[0]), ("atakhan bot", rules.ATAKHAN_PITS[1])):
        d, turret = min((math.dist(pit, t[1:]), t[0]) for t in parts[0][1] if t[0].endswith("-1") and "base" not in t[0])
        print(f"  {name:12} {turret:18} {d:.0f}")

    print(f"\nAll takes n={len(takes)}: share per class, and how often a fight happened in each")
    for w in WINDOWS:
        for r in RADII:
            n, fights = Counter(), Counter()
            for t in takes:
                k = rules.contest_class(t[3][r, w])
                n[k] += 1
                fights[k] += t[6]
            print(f"  T-{w}s {r}u  " + "  ".join(f"{k} {share(n[k], len(takes))} (fight {share(fights[k], n[k])})" for k in ("give", "unclear", "contest")))

    print("\nSplits at T-15s from 14:00 on (Voidgrubs: any time)")
    groups = defaultdict(list)
    for t in takes:
        if t[2] or t[1] == "voidgrubs":
            groups[t[0], t[1]].append(t)
    for key, ts in sorted(groups.items()):
        cells = []
        for r in (1800, 2400, 3000):
            n = Counter(rules.contest_class(t[3][r, 15]) for t in ts)
            cells.append(f"{r}u " + "/".join(f"{100 * n[k] / len(ts):.0f}" for k in ("give", "unclear", "contest")))
        print(f"  {key[0]} {key[1]:10} n={len(ts):5}  give/unclear/contest: " + "   ".join(cells))

    ring, lane = sum(t[4] for t in takes), sum(t[5] for t in takes)
    print(f"\nEnemies only in the 2000-3000 ring: {ring}; stayed in a lane throughout: {lane} ({share(lane, ring).strip()})")
    moved = [t for t in takes if rules.contest_class(t[3][3000, 15]) == "contest" and rules.contest_class(t[3][2000, 15]) != "contest"]
    print(f"Takes that become 'contest' going 2000 -> 3000: {len(moved)}; fight in {share(sum(t[6] for t in moved), len(moved)).strip()}")
    print(f"  of those, 3+ enemies counted even without lane-bound ring players: {share(sum(t[3][3000, 15] - t[5] >= 3 for t in moved), len(moved)).strip()}")
    gives = [t for t in takes if rules.contest_class(t[3][3000, 15]) == "give"]
    print(f"'give' at 3000/T-15 with 3+ enemies dead at the take: {sum(t[7] >= 3 for t in gives)} of {len(gives)} ({share(sum(t[7] >= 3 for t in gives), len(gives)).strip()})")


if __name__ == "__main__":
    main()
