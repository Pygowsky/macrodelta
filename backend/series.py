"""Lens 2: First Selection prep and the signature / ban-out watchlist."""

from collections import defaultdict
from itertools import combinations

from fastapi import APIRouter, Depends, HTTPException, Query

from .common import (CONTEST_CLASSES, LOW_SAMPLE, MID_LATE_S, TAKES_FROM, Era, Format, Games, Phase, SubEra, caveats, differs, icon_key, mean,
                     rate, team_or_404)
from .db import get_db
from .macro import MAJOR_SQL

router = APIRouter(prefix="/api/series", tags=["series"])

SIGNATURE_MIN_GAMES, SIGNATURE_MIN_SERIES_PCT = 4, 20
BAN_MIN_SERIES, BAN_MIN_SERIES_PCT = 5, 30
TAG_RULES = {
    "signature": f"One player picked it in {SIGNATURE_MIN_GAMES}+ games and in at least {SIGNATURE_MIN_SERIES_PCT}% of the series they played.",
    "ban_target": f"Opponents banned it in {BAN_MIN_SERIES}+ series and in at least {BAN_MIN_SERIES_PCT}% of the team's series.",
    "flex": "Two or more players who have been teammates in the same game each picked it at least twice. Roster replacements do not count.",
    "objective tags": f"Shown only with {LOW_SAMPLE}+ takes and a gap of at least 10 points and two standard errors. Champion tags compare with the team; team tags compare with all teams.",
}


def cell_stats(games):
    n, wins = len(games), sum(g["won"] for g in games)
    return {"n": n, "wins": wins, "losses": n - wins, "win_rate": rate(wins, n), "avg_duration_s": mean(sum(g["duration_s"] for g in games), n),
            "low_sample": n < LOW_SAMPLE}


def contest_stats(takes):
    """takes: aggregated rows with conceded, contest_class and n."""
    conceded = [t for t in takes if t["conceded"]]
    n = sum(t["n"] for t in conceded)
    return {"takes_by_team": rate(sum(t["n"] for t in takes) - n, sum(t["n"] for t in takes)), "opponent_takes": n,
            "team_response": {c: rate(sum(t["n"] for t in conceded if t["contest_class"] == c), n) for c in CONTEST_CLASSES}}


def era_block(db, team_id, scope, phase, split_games):
    where, args = scope.where()
    games = [dict(r) for r in db.execute(f"""
        SELECT g.game_id, g.game_no, g.duration_s, g.blue_team_id = ? AS blue, g.first_pick_team_id = ? AS first, g.winner_team_id = ? AS won,
               CASE WHEN g.prev_loser_team_id IS NULL THEN NULL ELSE g.prev_loser_team_id = ? END AS lost_previous
        FROM games g JOIN series s USING (series_id) WHERE {where} AND ? IN (g.blue_team_id, g.red_team_id)""", [team_id] * 4 + args + [team_id])]
    clock = {"mid_late": f"AND o.clock_s >= {MID_LATE_S}", "early": f"AND o.clock_s < {MID_LATE_S}", "all": ""}[phase]
    takes = [dict(r) for r in db.execute(f"""
        SELECT g.game_no, g.blue_team_id = ? AS blue, g.first_pick_team_id = ? AS first, o.family, o.contest_class, w.other_team_id = ? AS conceded, COUNT(*) AS n
        {TAKES_FROM} WHERE {where} AND ? IN (g.blue_team_id, g.red_team_id) {clock} GROUP BY 1, 2, 3, 4, 5, 6""", [team_id] * 3 + args + [team_id])]
    baseline = {(r["blue"], r["first"]): r for r in db.execute(f"""
        SELECT side.blue, (g.first_pick_team_id = g.blue_team_id) = side.blue AS first, COUNT(*) AS n,
               SUM((g.winner_team_id = g.blue_team_id) = side.blue) AS wins
        FROM games g JOIN series s USING (series_id) JOIN (SELECT 1 AS blue UNION ALL SELECT 0) side WHERE {where} GROUP BY 1, 2""", args)}
    confounded = scope.era == "2025"

    def matrix(games, takes):
        cells = []
        for blue in (1, 0):
            for first in (1, 0):
                possible = not confounded or blue == first
                here = [g for g in games if g["blue"] == blue and g["first"] == first]
                base = baseline.get((blue, first))
                cells.append({
                    "side": "blue" if blue else "red", "pick": "first" if first else "second", "possible": possible, **cell_stats(here),
                    "objectives": contest_stats([t for t in takes if t["blue"] == blue and t["first"] == first]),
                    "all_teams_win_rate": rate(base["wins"], base["n"]) if base else rate(0, 0),
                })
        return cells

    def whole(games, takes):
        by = lambda key, value: cell_stats([g for g in games if g[key] == value])
        return {
            "n": len(games), "overall": cell_stats(games), "matrix": matrix(games, takes),
            "by_side": {"blue": by("blue", 1), "red": by("blue", 0)},
            "by_pick": None if confounded else {"first": by("first", 1), "second": by("first", 0)},
            "objectives_by_family": {side: {f: contest_stats([t for t in takes if t["blue"] == blue and t["family"] == f]) for f in sorted({t["family"] for t in takes})}
                                     for side, blue in (("blue", 1), ("red", 0))},
        }

    def after(lost):
        subset = [g for g in games if g["lost_previous"] == lost]
        return {**cell_stats(subset), "cells": [{"side": "blue" if b else "red", "pick": "first" if f else "second",
                                                 **rate(sum(g["blue"] == b and g["first"] == f for g in subset), len(subset))} for b in (1, 0) for f in (1, 0)]}

    out = {"era": scope.era, "confounded": confounded, "confounded_note": "Blue = First Pick in every 2025 game." if confounded else None, **whole(games, takes),
           "previous_game": {"heuristic": True, "note": "Side and pick order after a loss or a win. This does not prove who held First Selection or what was chosen.",
                             "after_loss": after(1), "after_win": after(0)}}
    if split_games:
        out["game_1"] = whole([g for g in games if g["game_no"] == 1], [t for t in takes if t["game_no"] == 1])
        out["later_games"] = whole([g for g in games if g["game_no"] > 1], [t for t in takes if t["game_no"] > 1])
    return out


@router.get("/matrix")
def matrix(
    team_id: str,
    era: Era = Query("all", description="'all' returns 2025 and 2026 as separate blocks; they are never blended."),
    format: Format | None = None,
    game_no: int | None = Query(None, ge=1, le=5),
    game_1_vs_later: bool = Query(False, description="Add separate Game 1 and later-game blocks."),
    phase: Phase = Query("all", description="Which takes feed the objective contest rates."),
    db=Depends(get_db),
):
    if game_no and game_1_vs_later:
        raise HTTPException(422, "Use either game_no or game_1_vs_later, not both.")
    team = team_or_404(db, team_id)
    eras = {e: era_block(db, team_id, Games(e, None, format, game_no), phase, game_1_vs_later) for e in (("2026", "2025") if era == "all" else (era,))}
    counts = [b["n"] for b in eras.values()]
    small = any(c["possible"] and c["n"] < LOW_SAMPLE for b in eras.values() for c in b["matrix"])
    return {
        "n": {e: b["n"] for e, b in eras.items()}, "team": team,
        "scope": {"era": era, "format": format, "game_no": game_no, "game_1_vs_later": game_1_vs_later, "phase": phase},
        "eras": eras,
        "caveats": caveats("first_selection", "2025" in eras and "confounded_2025", "2025" in eras and "patch_15_9", "inferred", 0 in counts and "no_games", small and "low_sample"),
    }


def objective_profile(rows, base_contest, base_return):
    n = sum(r["n"] for r in rows)
    contest, major = sum(r["contests"] for r in rows), sum(r["majors"] for r in rows)
    tags = [{1: up, -1: down}[d] for d, up, down in (
        (differs(contest, n, base_contest), "contests_more", "contests_less"), (differs(major, n, base_return), "trades_more", "trades_less")) if d]
    return {"n": n, "contest": rate(contest, n), "major_return": rate(major, n), "tags": tags}


def share(profile, key):
    return profile[key]["count"] / profile["n"] if profile["n"] else None


@router.get("/watchlist")
def watchlist(
    team_id: str,
    era: Era = Query(description="Required. 'all' blends rule sets and says so in the response."),
    sub_era: SubEra | None = None,
    format: Format | None = None,
    limit: int = Query(20, ge=1, le=50),
    db=Depends(get_db),
):
    team, scope = team_or_404(db, team_id), Games(era, sub_era, format)
    where, args = scope.where()
    team_games = f"FROM games g JOIN series s USING (series_id) WHERE {where} AND ? IN (g.blue_team_id, g.red_team_id)"
    mine = [*args, team_id]
    n_games, n_series, wins = db.execute(f"SELECT COUNT(*), COUNT(DISTINCT g.series_id), COALESCE(SUM(g.winner_team_id = ?), 0) {team_games}", [team_id, *mine]).fetchone()

    picks = [dict(r) for r in db.execute(f"""
        SELECT p.player_id, TRIM(p.player_name) AS player_name, p.champion, g.series_id, g.game_id, s.start_utc, g.winner_team_id = p.team_id AS won, p.kills, p.deaths, p.assists
        FROM game_players p JOIN games g USING (game_id) JOIN series s USING (series_id) WHERE {where} AND p.team_id = ? ORDER BY s.start_utc, g.game_no""", mine)]
    bans = [dict(r) for r in db.execute(f"""
        SELECT d.champion, d.team_id = ? AS own, COUNT(*) AS n, COUNT(DISTINCT g.series_id) AS series, SUM(g.game_no = 1) AS game_1
        FROM draft_actions d JOIN games g USING (game_id) JOIN series s USING (series_id)
        WHERE {where} AND ? IN (g.blue_team_id, g.red_team_id) AND d.type = 'ban' GROUP BY 1, 2""", [team_id, *mine])]

    # What the team did when it conceded an objective from 14:00 on, per game, windows cut short left out.
    conceded = f"""SELECT o.game_id, COUNT(*) AS n, SUM(o.contest_class = 'contest') AS contests, SUM({MAJOR_SQL}) AS majors
                   {TAKES_FROM} WHERE {where} AND o.clock_s >= {MID_LATE_S} AND NOT w.truncated"""
    everyone = objective_profile([r for r in db.execute(conceded, args) if r["n"]], None, None)
    by_game = {r["game_id"]: r for r in db.execute(conceded + " AND w.other_team_id = ? GROUP BY 1", mine)}
    profile = objective_profile(by_game.values(), share(everyone, "contest"), share(everyone, "major_return"))

    players, by_champion = defaultdict(list), defaultdict(list)
    for p in picks:
        players[p["player_id"]].append(p)
        by_champion[p["champion"]].append(p)
    lineup = defaultdict(set)
    for p in picks:
        lineup[p["game_id"]].add(p["player_id"])
    teammates = {pair for ids in lineup.values() for pair in combinations(sorted(ids), 2)}
    against = {b["champion"]: b for b in bans if not b["own"]}

    def pick_record(rows):
        n, won = len(rows), sum(r["won"] for r in rows)
        return {"n": n, "wins": won, "win_rate": rate(won, n)}

    def picked_by(rows):
        """Who picked it, with each player's first and last game for the team in this scope."""
        counts = defaultdict(int)
        for r in rows:
            counts[r["player_id"]] += 1
        return [{"player_name": players[i][-1]["player_name"], "n": n, "team_games": len(players[i]), "first_game_utc": players[i][0]["start_utc"],
                 "last_game_utc": players[i][-1]["start_utc"]} for i, n in sorted(counts.items(), key=lambda kv: -kv[1])]

    pools, signatures = [], defaultdict(list)
    for player_id, rows in players.items():
        series_played = len({r["series_id"] for r in rows})
        champions = defaultdict(list)
        for r in rows:
            champions[r["champion"]].append(r)
        pool = []
        for champion, used in sorted(champions.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            series_rate = rate(len({u["series_id"] for u in used}), series_played)
            signature = len(used) >= SIGNATURE_MIN_GAMES and series_rate["pct"] >= SIGNATURE_MIN_SERIES_PCT
            if signature:
                signatures[champion].append(rows[-1]["player_name"])
            pool.append({"champion": champion, "icon_key": icon_key(champion), **pick_record(used), "series_rate": series_rate, "signature": signature,
                         **{f"avg_{k}": mean(sum(u[k] for u in used), len(used), 1) for k in ("kills", "deaths", "assists")}})
        pools.append({"player_id": player_id, "player_name": rows[-1]["player_name"], "n": len(rows), "series": series_played,
                      "unique_champions": len(pool), "champions": pool[:8]})
    pools.sort(key=lambda p: (-p["n"], p["player_name"]))

    champions = []
    for champion in by_champion.keys() | against.keys():
        rows, ban = by_champion.get(champion, []), against.get(champion)
        pickers = defaultdict(int)
        for r in rows:
            pickers[r["player_id"]] += 1
        banned = {"n": ban["n"] if ban else 0, "game_rate": rate(ban["n"] if ban else 0, n_games),
                  "series_rate": rate(ban["series"] if ban else 0, n_series), "in_game_1": ban["game_1"] if ban else 0}
        tags = [tag for tag, on in (
            ("signature", champion in signatures),
            ("ban_target", ban and ban["series"] >= BAN_MIN_SERIES and banned["series_rate"]["pct"] >= BAN_MIN_SERIES_PCT),
            ("flex", any(pair in teammates for pair in combinations(sorted(i for i, c in pickers.items() if c >= 2), 2)))) if on]
        champions.append({
            "champion": champion, "icon_key": icon_key(champion), "tags": tags, "picks": {**pick_record(rows), "low_sample": len(rows) < LOW_SAMPLE},
            "picked_by": picked_by(rows), "split_stint": any(pair not in teammates for pair in combinations(sorted(pickers), 2)),
            "signature_of": signatures.get(champion, []), "bans_against": banned,
            "objective_profile": objective_profile([by_game[r["game_id"]] for r in rows if r["game_id"] in by_game],
                                                   share(profile, "contest"), share(profile, "major_return")),
        })
    champions.sort(key=lambda c: (-len(c["tags"]), -(c["picks"]["n"] + c["bans_against"]["n"]), c["champion"]))
    own_bans = sorted((b for b in bans if b["own"]), key=lambda b: (-b["n"], b["champion"]))[:10]
    return {
        "n": {"games": n_games, "series": n_series}, "team": team, "record": {"n": n_games, "wins": wins, "win_rate": rate(wins, n_games)},
        "scope": {"era": era, "sub_era": sub_era, "format": format, "limit": limit},
        "tag_rules": TAG_RULES,
        "team_profile": {"description": "When this team conceded an objective from 14:00 on.", **profile, "all_teams": everyone},
        "champions_total": len(champions), "champions": champions[:limit],
        "players": pools,
        "bans_by_team": [{"champion": b["champion"], "icon_key": icon_key(b["champion"]), "n": b["n"], "game_rate": rate(b["n"], n_games)} for b in own_bans],
        "caveats": caveats("fearless", "association", "inferred", *scope.caveat_codes(), n_games == 0 and "no_games", "low_sample"),
    }
