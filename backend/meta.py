import json

from fastapi import APIRouter, Depends

from .common import FORCED_GIVE_DEAD, LOW_SAMPLE, MID_LATE_S, TRADE_CLASSES, caveats, champion_keys
from .db import get_db

router = APIRouter(prefix="/api", tags=["meta"])

FIELD_NOTES = {
    "allies_near": "Excludes dead allies. Distinct teammates of the taking team who were alive and inside the contest radius in any snapshot of the lookback window.",
    "enemies_2000": "Excludes dead enemies. Same counting as allies_near, for the conceding team at 2,000 units.",
    "enemies_3000": "As enemies_2000, at 3,000 units. Kept for auditing; it over-counts fights.",
    "enemies_dead": f"Players on the conceding team who were dead at the take. A give with {FORCED_GIVE_DEAD}+ dead is reported as a forced give.",
    "gold_diff": "Taking team minus conceding team, total gold earned, at the take.",
    "gold_diff_delta_60s": "Change in gold_diff from 60s before to 60s after the take. Positive favours the taking team.",
    "major_return": "The conceding team gained at least one epic, inhibitor or tower within 60s either side of the take. Comparable across eras.",
    "any_return": "Any trade_class other than no_return and game_end. Not comparable across eras because of plates.",
    "truncated": "The game ended before the 60s window closed, so the return is unknown.",
    "events_complete": "0 for five 2026 Game 1s whose feed starts late. Their gameplay and final drafts are complete.",
    "voidgrubs": "Consecutive Voidgrubs by one team form a single take; count is how many.",
}


@router.get("/meta")
def meta(db=Depends(get_db)):
    info = {}
    for key, value in db.execute("SELECT key, value FROM build_info"):
        try:
            info[key] = json.loads(value)
        except ValueError:
            info[key] = value
    count = lambda column: db.execute(f"SELECT {column} AS k, COUNT(*) AS n FROM games GROUP BY 1 ORDER BY 1").fetchall()

    teams = {}
    for r in db.execute("""SELECT t.team_id, t.name, g.era, s.league, COUNT(*) AS n FROM teams t
                           JOIN games g ON t.team_id IN (g.blue_team_id, g.red_team_id) JOIN series s USING (series_id)
                           GROUP BY 1, 3, 4 ORDER BY t.name COLLATE NOCASE"""):
        team = teams.setdefault(r["team_id"], {"team_id": r["team_id"], "name": r["name"], "leagues": [], "games": {"2025": 0, "2026": 0}})
        team["games"][str(r["era"])] += r["n"]
        if r["league"] not in team["leagues"]:
            team["leagues"].append(r["league"])
    for team in teams.values():
        eras = [e for e, n in team["games"].items() if n]
        team["availability"] = f"{eras[0]}_only" if len(eras) == 1 else "both"

    leagues = {}
    for r in db.execute("SELECT s.league, g.era, COUNT(*) AS n FROM games g JOIN series s USING (series_id) GROUP BY 1, 2"):
        leagues.setdefault(r["league"], {"league": r["league"], "games": {"2025": 0, "2026": 0}})["games"][str(r["era"])] = r["n"]
    for item in leagues.values():
        eras = [e for e, n in item["games"].items() if n]
        item["availability"] = f"{eras[0]}_only" if len(eras) == 1 else "both"

    champions = champion_keys()
    base = f"https://ddragon.leagueoflegends.com/cdn/{champions['version']}/img/champion"
    return {
        "n": {"games": sum(r["n"] for r in count("era")), "teams": len(teams)},
        "teams": list(teams.values()),
        "leagues": list(leagues.values()),
        "eras": [{"era": str(r["k"]), "n": r["n"]} for r in count("era")],
        "sub_eras": [{"sub_era": r["k"], "n": r["n"]} for r in count("sub_era")],
        "build_info": info,
        "trade_classes_in_priority_order": TRADE_CLASSES,
        "thresholds": {"mid_late_from_s": MID_LATE_S, "forced_give_min_dead": FORCED_GIVE_DEAD, "low_sample_below": LOW_SAMPLE},
        "field_notes": FIELD_NOTES,
        "champions": {"version": champions["version"], "icon_url": base + "/{key}.png", "keys": champions["keys"]},
        "caveats": caveats("inferred", "plates_2026", "patch_15_9", "confounded_2025", "first_selection")
        + [{"code": "lck_2025_only", "text": "The dataset has no 2026 LCK games. LCK teams can only be scouted under 2025 rules."}],
    }
