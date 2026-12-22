"""Lens 1: objective trades."""

from collections import Counter
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from macrodelta.rules import POSITION_STEP_S, decode_positions

from .common import (CLOUD9, CONTEST_CLASSES, FORCED_GIVE_SQL, LOW_SAMPLE, TAKES_FROM, TRADE_CLASSES, TakeFilter, TradeClass, caveats,
                     icon_key, mean, rate, team_or_404)
from .db import get_db

router = APIRouter(prefix="/api/macro", tags=["macro"])

GAINS = ("towers", "plates", "inhibitors", "epics", "conceding_kills", "taking_kills")
MAJOR_SQL = "(w.epics + w.inhibitors + w.towers > 0)"
ROLE_SQL = {"conceding": "w.other_team_id = ?", "taking": "o.team_id = ?"}
GOLD_CONTEXT_S = 120


def grouped(db, filters, role=None, team_id=None):
    """Takes in scope, pre-aggregated by everything the summary slices on."""
    where, args = filters.where()
    if role:
        where += f" AND {ROLE_SQL[role]}"
        args = [*args, team_id]
    return db.execute(f"""
        SELECT o.family, o.contest_class, w.trade_class, w.truncated, g.era, {FORCED_GIVE_SQL} AS forced, {MAJOR_SQL} AS major,
               COUNT(*) AS n, SUM(w.gold_diff_delta_60s) AS delta, {', '.join(f'SUM(w.{c}) AS {c}' for c in GAINS)}
        {TAKES_FROM} WHERE {where} GROUP BY 1, 2, 3, 4, 5, 6, 7""", args).fetchall()


def block(rows, filters, exclude_truncated, role=None):
    """One card. n is the denominator of every rate; n_total is what matched before exclusions."""
    kept = [r for r in rows if not (exclude_truncated and r["truncated"]) and not (filters.exclude_forced_gives and r["forced"])]
    n = sum(r["n"] for r in kept)
    contest, trade, totals = Counter(), Counter(), Counter()
    for r in kept:
        contest[r["contest_class"]] += r["n"]
        trade[r["trade_class"]] += r["n"]
        totals["major"] += r["n"] * r["major"]
        for c in ("delta", *GAINS):
            totals[c] += r[c]
    delta = mean(totals["delta"], n)
    out = {
        "n": n, "n_total": sum(r["n"] for r in rows), "n_truncated": sum(r["n"] for r in rows if r["truncated"]),
        "n_forced_gives": sum(r["n"] for r in rows if r["forced"]), "low_sample": n < LOW_SAMPLE,
        "contest_class": {c: rate(contest[c], n) for c in CONTEST_CLASSES},
        "trade_class": {c: rate(trade[c], n) for c in TRADE_CLASSES if c != "game_end" or not exclude_truncated},
        "major_return": rate(totals["major"], n),
        "any_return": rate(n - trade["no_return"] - trade["game_end"], n),
        "avg_gold_diff_delta_60s": delta,
        "avg_gains": {c: mean(totals[c], n, 2) for c in GAINS},
    }
    if role:
        out["avg_gold_swing_for_team"] = delta if role == "taking" or not delta else -delta
    return out


def card(rows, filters, exclude_truncated, role=None):
    split = lambda key: {v: [r for r in rows if r[key] == v] for v in sorted({r[key] for r in rows})}
    return {
        **block(rows, filters, exclude_truncated, role),
        "by_family": {k: block(v, filters, exclude_truncated, role) for k, v in split("family").items()},
        "by_contest_class": {k: block(v, filters, exclude_truncated, role) for k, v in split("contest_class").items()},
    }


@router.get("/summary")
def summary(
    team_id: str,
    self_team_id: str = Query(CLOUD9, description="Your own team, for the self-scout card."),
    exclude_truncated: bool = Query(True, description="Leave windows cut short by the end of the game out of every rate."),
    filters: TakeFilter = Depends(),
    db=Depends(get_db),
):
    def profile(team):
        cards = {role: card(grouped(db, filters, role, team["team_id"]), filters, exclude_truncated, role) for role in ROLE_SQL}
        return {"team": team, "n": sum(c["n"] for c in cards.values()), **cards}

    scout = profile(team_or_404(db, team_id))
    own = scout if self_team_id == team_id else profile(team_or_404(db, self_team_id))
    everyone = grouped(db, filters)
    per_era = Counter()
    for r in everyone:
        per_era[str(r["era"])] += r["n"]
    cards = [p[role] for p in (scout, own) for role in ROLE_SQL]
    return {
        "n": scout["n"],
        "scope": {**filters.scope(), "exclude_truncated": exclude_truncated},
        "roles": {"conceding": "The opponent took the objective. contest_class says how this team responded; returns are what it got back.",
                  "taking": "This team took the objective. contest_class says how opponents responded; returns are what they got back."},
        "scout": scout,
        "self_scout": own,
        "baseline": {"description": "Every take by any team in the same scope.", "n_total_by_era": dict(per_era), **block(everyone, filters, exclude_truncated)},
        "caveats": caveats(*filters.caveat_codes(), any(c["n_total"] == 0 for c in cards) and "no_games", any(c["low_sample"] for c in cards) and "low_sample"),
    }


TAKE_COLUMNS = f"""o.take_id, o.game_id, g.series_id, g.game_no, g.patch, g.era, g.sub_era, s.event, s.format, s.start_utc,
    o.clock_s, o.start_clock_s, o.family, o.subtype, o.count, o.team_id, tk.name AS team_name, w.other_team_id, ot.name AS other_team_name,
    CASE WHEN o.team_id = g.blue_team_id THEN 'blue' ELSE 'red' END AS team_side,
    o.contest_class, o.allies_near, o.enemies_2000, o.enemies_3000, o.enemies_dead, {FORCED_GIVE_SQL} AS forced_give, o.gold_diff,
    w.trade_class, w.towers, w.plates, w.inhibitors, w.epics, w.conceding_kills, w.taking_kills, w.gold_diff_delta_60s, w.truncated"""
GOLD_FOR_TEAM_SQL = "w.gold_diff_delta_60s * CASE WHEN o.team_id = :team THEN 1 ELSE -1 END"
CONTEST_ORDER_SQL = "CASE o.contest_class WHEN 'give' THEN 0 WHEN 'unclear' THEN 1 ELSE 2 END"
TRADE_ORDER_SQL = "CASE w.trade_class " + " ".join(f"WHEN '{c}' THEN {len(TRADE_CLASSES) - i}" for i, c in enumerate(TRADE_CLASSES)) + " END"
SORT_SQL = {"date": "s.start_utc", "clock": "o.clock_s", "objective": "o.family", "contest": CONTEST_ORDER_SQL,
            "return": f"{MAJOR_SQL} {{dir}}, {TRADE_ORDER_SQL}", "gold": GOLD_FOR_TEAM_SQL}
TAKE_FROM = TAKES_FROM + " JOIN teams tk ON tk.team_id = o.team_id JOIN teams ot ON ot.team_id = w.other_team_id"


@router.get("/takes")
def takes(
    team_id: str,
    role: Literal["conceding", "taking", "any"] = "any",
    trade_class: TradeClass | None = None,
    exclude_truncated: bool = False,
    sort: Literal["date", "clock", "objective", "contest", "return", "gold"] = Query("date", description="Applied to every matching take, not just the page. gold is from the team's side."),
    order: Literal["asc", "desc"] = "desc",
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    filters: TakeFilter = Depends(),
    db=Depends(get_db),
):
    team = team_or_404(db, team_id)
    where, args = filters.where()
    if role == "any":
        where += " AND ? IN (o.team_id, w.other_team_id)"
    else:
        where += f" AND {ROLE_SQL[role]}"
    args.append(team_id)
    if trade_class:
        where += " AND w.trade_class = ?"
        args.append(trade_class)
    if exclude_truncated:
        where += " AND NOT w.truncated"
    if filters.exclude_forced_gives:
        where += f" AND NOT {FORCED_GIVE_SQL}"
    n = db.execute(f"SELECT COUNT(*) {TAKES_FROM} WHERE {where}", args).fetchone()[0]
    ordering = SORT_SQL[sort].replace("{dir}", order)
    if sort == "gold":
        ordering, args = ordering.replace(":team", "?"), [*args, team_id]
    rows = db.execute(f"""SELECT {TAKE_COLUMNS} {TAKE_FROM} WHERE {where}
                          ORDER BY {ordering} {order}, s.start_utc DESC, g.series_id, g.game_no, o.clock_s, o.take_id LIMIT ? OFFSET ?""", [*args, limit, offset])
    return {
        "n": n, "limit": limit, "offset": offset, "team": team,
        "scope": {**filters.scope(), "role": role, "trade_class": trade_class, "exclude_truncated": exclude_truncated, "sort": sort, "order": order},
        "takes": [{**dict(r), "role": "taking" if r["team_id"] == team_id else "conceding"} for r in rows],
        "caveats": caveats(*filters.caveat_codes(), n == 0 and "no_games"),
    }


@router.get("/takes/{take_id}")
def take_detail(take_id: int, db=Depends(get_db)):
    if not 0 < take_id < 2**63:
        raise HTTPException(404, f"Unknown take_id {take_id}")
    take = db.execute("SELECT * FROM objective_takes WHERE take_id = ?", (take_id,)).fetchone()
    if take is None:
        raise HTTPException(404, f"Unknown take_id {take_id}")
    window = db.execute("SELECT * FROM trade_windows WHERE take_id = ?", (take_id,)).fetchone()
    game = dict(db.execute("""SELECT g.*, s.event, s.stage, s.league, s.format, s.start_utc, b.name AS blue_team_name, r.name AS red_team_name
                              FROM games g JOIN series s USING (series_id) JOIN teams b ON b.team_id = g.blue_team_id
                              JOIN teams r ON r.team_id = g.red_team_id WHERE g.game_id = ?""", (take["game_id"],)).fetchone())
    players = [{**dict(r), "side": "blue" if r["slot"] < 5 else "red", "icon_key": icon_key(r["champion"])} for r in db.execute(
        "SELECT slot, team_id, player_id, TRIM(player_name) AS player_name, champion FROM game_players WHERE game_id = ? ORDER BY slot", (take["game_id"],))]
    slots = {p["player_id"]: p["slot"] for p in players}
    events = [{**dict(r), "target_slot": slots.get(r["target"]) if r["kind"] == "kill" else None} for r in db.execute(
        "SELECT seq, offset_s, kind, team_id, target, x, y FROM window_events WHERE take_id = ? ORDER BY seq", (take_id,))]
    positions = [{"offset_s": r["offset_s"], "players": [{"slot": i, **p} for i, p in enumerate(decode_positions(r["positions"]))]} for r in db.execute(
        "SELECT offset_s, positions FROM window_positions WHERE take_id = ? ORDER BY offset_s", (take_id,))]
    sign = 1 if take["team_id"] == game["blue_team_id"] else -1
    gold = [{"clock_s": r["clock_s"], "offset_s": r["clock_s"] - take["clock_s"], "gold_diff_blue": r["gold_diff"], "gold_diff_taking": sign * r["gold_diff"]}
            for r in db.execute("SELECT clock_s, gold_diff FROM gold_timeline WHERE game_id = ? AND clock_s BETWEEN ? AND ? ORDER BY clock_s",
                                (take["game_id"], take["clock_s"] - GOLD_CONTEXT_S, take["clock_s"] + GOLD_CONTEXT_S))]
    return {
        "n": {"takes": 1, "window_events": len(events), "position_frames": len(positions), "gold_points": len(gold)},
        "scope": {"era": str(game["era"]), "sub_era": game["sub_era"], "patch": game["patch"]},
        "objective_take": dict(take), "trade_window": dict(window), "game": game, "players": players,
        "window_events": events, "window_positions": positions, "gold_timeline": gold,
        "trail_rules": {
            "step_s": POSITION_STEP_S,
            "break_when": ["either end of the segment has alive=false", "the later point has jump=true (recall, teleport or respawn)",
                           "x or y is null", "consecutive offsets are more than step_s apart (no snapshot was close enough)"],
        },
        "caveats": caveats("inferred", game["era"] == 2025 and take["family"] in ("voidgrubs", "herald") and "patch_15_9"),
    }
