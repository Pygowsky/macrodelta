"""Turn one GRID series feed into plain rows. Reads the raw feed; never writes to it."""

import json
import math
import os
from bisect import bisect_right
from collections import Counter, defaultdict
from compression import zstd
from pathlib import Path

from . import rules

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("STL_DATA_DIR", ROOT.parent / "stl-hackathon-2026-grid-starter"))
DRAFT_EVENTS = {"banned", "picked", "!banned", "!picked"}


def feed_path(series_id):
    return DATA_DIR / "lol" / f"events_{series_id}_grid.jsonl.zst"


def touched_game(event):
    """The delta names the game an event belongs to; the state describes it."""
    delta = (event.get("seriesStateDelta") or {}).get("games") or []
    games = (event.get("seriesState") or {}).get("games") or []
    game_id = delta[0]["id"] if delta else (games[0]["id"] if len(games) == 1 else None)
    return game_id, next((g for g in games if g["id"] == game_id), None), (delta[0] if delta else {})


class GameLog:
    """Everything observed for one game id, in feed order."""

    def __init__(self):
        self.clock = None
        self.snaps = []      # (clock, {player: (x, y)}, {team: gold}, frozenset(dead players))
        self.dead = set()
        self.epics, self.kills, self.structures, self.plates = [], [], [], []
        self.draft, self.draft_undos = {}, 0
        self.dropped = Counter()

    def snapshot(self, clock, game):
        pos, gold = {}, {}
        for team in game.get("teams") or []:
            if "totalMoneyEarned" in team:
                gold[team["id"]] = team["totalMoneyEarned"]
            for p in team.get("players") or []:
                if p.get("position"):
                    pos[p["id"]] = (round(p["position"]["x"]), round(p["position"]["y"]))
        if len(pos) >= 10 and len(gold) == 2:
            while self.snaps and self.snaps[-1][0] >= clock:  # same second, or a short clock rewind
                self.snaps.pop()
            self.snaps.append((clock, pos, gold, frozenset(self.dead)))


def read_feed(series_id):
    """-> (final state per session, {game_id: GameLog}, feed has its opening event)"""
    logs = defaultdict(GameLog)
    finals, final, opened = [], None, False
    with zstd.open(feed_path(series_id), "rt", encoding="utf-8") as f:
        for line in f:
            for ev in json.loads(line)["events"]:
                kind, action = ev["type"], ev["action"]
                if kind == "grid-started-feed":
                    opened = True
                    if final:
                        finals.append(final)
                    final = None
                if ev.get("includesFullState") and ev.get("seriesState"):
                    final = ev["seriesState"]
                gid, game, delta = touched_game(ev)
                if gid is None:
                    continue
                log = logs[gid]
                if action in DRAFT_EVENTS:
                    changed = delta.get("draftActions") or []
                    if action.startswith("!"):
                        log.draft_undos += 1
                        if not changed:  # undoing the first ban removes the whole game, so no action is named
                            log.draft.clear()
                    for a in changed:
                        if action.startswith("!"):
                            log.draft.pop(a["id"], None)
                        else:
                            log.draft[a["id"]] = (int(a["sequenceNumber"]), a["type"], a["drafter"]["id"],
                                                  a["draftable"]["id"], a["draftable"]["name"])
                    continue
                if kind == "series-!started-game":
                    logs[gid] = GameLog()  # discard everything seen before the rollback
                    continue
                if action.startswith("!") or game is None:
                    continue
                clock = (game.get("clock") or {}).get("currentSeconds")
                if clock is None:
                    continue
                if log.clock is not None and clock - log.clock > rules.CLOCK_JUMP_S:
                    log.dropped[kind] += 1
                    continue
                log.clock = clock

                actor, target = ev["actor"], ev["target"]
                astate, tstate = actor.get("state") or {}, target.get("state") or {}
                team = astate.get("teamId") or (actor["id"] if actor["type"] == "team" else None)
                if action == "killed" and target["type"] == "player":
                    log.dead.add(target["id"])
                    p = (tstate.get("game") or {}).get("position") or {}
                    log.kills.append((clock, team, target["id"], p.get("x"), p.get("y")))
                elif kind == "game-respawned-player":
                    log.dead.discard(target["id"])
                elif action == "destroyed":
                    log.structures.append((clock, team, target["id"]))
                elif action == "completed" and target["type"] in rules.EPICS:
                    p = (astate.get("game") or {}).get("position") or {}
                    log.epics.append((clock, team, target["type"], p.get("x"), p.get("y")))
                elif action == "completed" and target["type"].startswith("destroyTurretPlate"):
                    log.plates.append((clock, team, target["type"].removeprefix("destroyTurretPlate")))
                log.snapshot(clock, game)
    if final:
        finals.append(final)
    return finals, logs, opened


def group_takes(epics):
    """One take per epic; Voidgrubs killed by one team in quick succession become a single take."""
    takes, open_grubs = [], {}
    for clock, team, name, x, y in epics:
        family, subtype = rules.EPICS[name]
        last = open_grubs.get(team)
        if family == "voidgrubs" and last and clock - last["clock"] <= rules.GRUB_GROUP_GAP_S:
            last["clock"], last["count"] = clock, last["count"] + 1
            continue
        pits = rules.PITS[family]
        pit = min(pits, key=lambda p: math.dist(p, (x, y))) if len(pits) > 1 else pits[0]
        take = {"clock": clock, "start": clock, "family": family, "subtype": subtype, "count": 1, "team": team, "pit": pit}
        if family == "voidgrubs":
            open_grubs[team] = take
        takes.append(take)
    return sorted(takes, key=lambda t: (t["clock"], t["family"], t["team"]))


def near_players(snaps, clocks, players, pit, clock, radius, window):
    """Distinct players alive and within radius of the pit in any snapshot from clock-window to clock."""
    lo, hi = bisect_right(clocks, clock - window - 1), bisect_right(clocks, clock)
    return {p for _, pos, _, dead in snaps[lo:hi] for p in players
            if p not in dead and p in pos and math.dist(pos[p], pit) <= radius}


def is_jump(a, b, seconds):
    """Faster than any walk or dash: a recall, teleport or respawn."""
    return math.dist(a, b) > 1500 + 700 * seconds


def build_game(state, log):
    """Rows for one finished game, keyed by table name (take ids are assigned later)."""
    side = {t["side"]: t for t in state["teams"]}
    blue, red = side["blue"]["id"], side["red"]["id"]
    duration = state["clock"]["currentSeconds"]
    snaps, clocks = log.snaps, [s[0] for s in log.snaps]
    where = {s["id"]: (round(s["position"]["x"]), round(s["position"]["y"])) for s in state["structures"]}

    # Substituted-out players can stay "active" with an empty champion.
    roster = [(t["id"], p) for t in (side["blue"], side["red"]) for p in t["players"]
              if p["participationStatus"] == "active" and (p.get("character") or {}).get("id")]
    if [t for t, _ in roster] != [blue] * 5 + [red] * 5:
        raise ValueError(f"game {state['id']} does not have five players per side")
    players = [(slot, team, p["id"], p["name"], p["character"]["id"], p["character"]["name"],
                p["kills"], p["deaths"], p["killAssistsGiven"]) for slot, (team, p) in enumerate(roster)]
    ids = [p[2] for p in players]
    members = {blue: ids[:5], red: ids[5:]}
    draft = sorted((int(a["sequenceNumber"]), a["type"], a["drafter"]["id"], a["draftable"]["id"], a["draftable"]["name"])
                   for a in state["draftActions"])

    def gold(clock):
        g = snaps[max(0, bisect_right(clocks, clock) - 1)][2]
        return g[blue] - g[red]

    # Player indexes at which a raw snapshot shows an impossible move.
    jumps = [(b[0], i) for a, b in zip(snaps, snaps[1:]) for i, p in enumerate(ids)
             if p in a[1] and p in b[1] and is_jump(a[1][p], b[1][p], b[0] - a[0])]
    jump_clocks = [j[0] for j in jumps]

    takes = group_takes(log.epics)
    timeline = [(c, "kill", t, v, x and round(x), y and round(y)) for c, t, v, x, y in log.kills]
    for c, t, s in log.structures:
        kind = "tower" if "turret" in s else "inhibitor" if "inhibitor" in s else "nexus"
        timeline.append((c, kind, t, s, *where[s]))
    for c, t, name in log.plates:
        lane, tier = name.rstrip("123").lower(), name[-1] if name[-1].isdigit() else "1"
        turret = f"{'red' if t == blue else 'blue'}-turret-{lane}-{tier}"
        timeline.append((c, "plate", t, turret, *where[turret]))
    timeline += [(t["clock"], "epic", t["team"], t["subtype"], *t["pit"], n) for n, t in enumerate(takes)]
    timeline.sort(key=lambda e: e[0])

    for n, take in enumerate(takes):
        clock, team, pit = take["clock"], take["team"], take["pit"]
        other = red if team == blue else blue
        sign = 1 if team == blue else -1
        near = lambda who, radius: len(near_players(snaps, clocks, members[who], pit, clock, radius, rules.CONTEST_WINDOW_S))
        at = snaps[max(0, bisect_right(clocks, clock) - 1)]
        by_radius = {r: near(other, r) for r in {*rules.STORED_RADII, rules.CONTEST_RADIUS}}
        take.update(allies=near(team, rules.CONTEST_RADIUS), enemies=by_radius,
                    dead=sum(p in at[3] for p in members[other]), gold=sign * gold(clock),
                    contest=rules.contest_class(by_radius[rules.CONTEST_RADIUS]))

        span = rules.TRADE_WINDOW_S
        events = [e for e in timeline if abs(e[0] - clock) <= span and not (e[1] == "epic" and e[6] == n)]
        gained = Counter(e[1] for e in events if e[2] == other)
        result = {"towers": gained["tower"], "plates": gained["plate"], "inhibitors": gained["inhibitor"], "epics": gained["epic"],
                  "conceding_kills": gained["kill"], "taking_kills": sum(e[1] == "kill" and e[2] == team for e in events)}
        truncated = clock + span > duration
        take["window"] = {"other": other, **result, "delta": sign * (gold(clock + span) - gold(clock - span)), "truncated": int(truncated),
                          "class": rules.trade_class(truncated=truncated, **result)}
        take["events"] = [(i, e[0] - clock, e[1], e[2], e[3], e[4], e[5]) for i, e in enumerate(events)]

        rows, prev = [], None
        for offset in range(-span, span + 1, rules.POSITION_STEP_S):
            t = clock + offset
            i = bisect_right(clocks, t)
            best = min((s for s in snaps[max(0, i - 1):i + 1]), key=lambda s: abs(s[0] - t), default=None)
            if best is None or abs(best[0] - t) > rules.POSITION_TOLERANCE_S or t > duration:
                continue
            moved = {j[1] for j in jumps[bisect_right(jump_clocks, prev):bisect_right(jump_clocks, best[0])]} if prev is not None else set()
            rows.append((offset, rules.encode_positions([best[1].get(p) for p in ids], [p not in best[3] for p in ids],
                                                        [k in moved for k in range(10)])))
            prev = best[0]
        take["positions"] = rows

    return {
        "game_id": state["id"], "game_no": state["sequenceNumber"], "patch": state["titleVersion"]["name"], "duration": duration,
        "blue": blue, "red": red, "winner": next(t["id"] for t in state["teams"] if t["won"]),
        "first_pick": next(a[2] for a in draft if a[1] == "pick"), "draft": draft, "players": players, "takes": takes,
        "gold": [(c, gold(c)) for c in range(0, duration + 1, rules.GOLD_STEP_S)],
        "dropped": log.dropped, "draft_undos": log.draft_undos,
        "checks": reconcile(state, log, takes, draft, blue, red),
    }


def reconcile(state, log, takes, draft, blue, red):
    """Compare replayed events with GRID's final box score. Returns the names of checks that differ."""
    issues = []
    replayed = sorted(log.draft.values())
    if replayed != draft:
        issues.append("draft")
    for t in state["teams"]:
        done = {o["type"]: o["completionCount"] for o in t["objectives"]}
        seen = Counter(e[2] for e in log.epics if e[1] == t["id"])
        if any(done.get(name, 0) != seen[name] for name in rules.EPICS):
            issues.append("epics")
        if sum(k["count"] for k in takes if k["team"] == t["id"]) != sum(seen.values()):
            issues.append("grouping")
        if done.get("destroyTower", 0) != sum(s[1] == t["id"] and "turret" in s[2] for s in log.structures):
            issues.append("towers")
        ids = {p["id"] for p in t["players"]}
        if sum(p["deaths"] for p in t["players"]) != sum(k[2] in ids for k in log.kills):
            issues.append("deaths")
        if t["kills"] != sum(k[1] == t["id"] for k in log.kills):
            issues.append("team_kills")
        enemy_side = "red" if t["id"] == blue else "blue"
        if any(s[1] == t["id"] and not s[2].startswith(enemy_side) for s in log.structures):
            issues.append("structure_owner")
    return issues


def parse_series(series_id):
    finals, logs, opened = read_feed(series_id)
    games = []
    for state in finals:
        if state.get("valid"):
            games += [build_game(g, logs[g["id"]]) for g in state["games"] if g["finished"]]
    games.sort(key=lambda g: g["game_no"])
    for i, g in enumerate(games):
        before = games[i - 1] if i and games[i - 1]["game_no"] == g["game_no"] - 1 else None
        g["prev_loser"] = before and (before["red"] if before["winner"] == before["blue"] else before["blue"])
        # A late feed start only touches the first game; every later game is whole.
        g["events_complete"] = int(opened or i > 0)
    return {"series_id": series_id, "format": finals[-1]["format"], "games": games,
            "dropped_all": sum((log.dropped for log in logs.values()), Counter()),
            "draft_undos_all": sum(log.draft_undos for log in logs.values())}
