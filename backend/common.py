"""Shared filters, rates and caveats."""

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import HTTPException, Query

from macrodelta import rules

CLOUD9 = "47351"
MID_LATE_S = 14 * 60
FORCED_GIVE_DEAD = 3
LOW_SAMPLE = 20

Era = Literal["2025", "2026", "all"]
SubEra = Literal["2025_pre_15_9", "2025_post_15_9", "2026"]
Phase = Literal["mid_late", "early", "all"]
Family = Literal["drake", "elder", "baron", "herald", "voidgrubs", "atakhan"]
Contest = Literal["give", "unclear", "contest"]
TradeClass = Literal["game_end", "objective_trade", "tower_trade", "kill_trade", "plate_trade", "no_return"]
Format = Literal["best-of-1", "best-of-3", "best-of-5"]
TRADE_CLASSES = TradeClass.__args__
CONTEST_CLASSES = Contest.__args__

FORCED_GIVE_SQL = f"(o.contest_class = 'give' AND o.enemies_dead >= {FORCED_GIVE_DEAD})"
TAKES_FROM = """FROM objective_takes o JOIN trade_windows w ON w.take_id = o.take_id
                JOIN games g ON g.game_id = o.game_id JOIN series s ON s.series_id = g.series_id"""

CAVEATS = {
    "inferred": "contest_class and trade_class are inferred from positions and events, not recorded by GRID. Exact rules: /api/meta build_info.",
    "era_blended": "This response blends 2025 and 2026 games, which were played under different rules. Use it only as an overview.",
    "plates_2026": "Plates exist on every lane turret in 2026 but only on outer turrets before 14:00 in 2025. Do not compare plate_trade, no_return or any_return across eras; use major_return.",
    "patch_15_9": "2025 changed at patch 15.9: Voidgrubs went from two waves (6:00) to one (8:00), and Herald moved from 16:00 to 15:00. Use sub_era to separate them.",
    "grubs_phase": "Voidgrubs are nearly always taken before 14:00, so phase=mid_late hides most of them. Use phase=early or phase=all.",
    "confounded_2025": "In every 2025 game the Blue team also picked first, so side and pick order cannot be separated.",
    "first_selection": "GRID never records which team held First Selection or what it chose. Side and pick order are observed; prev_loser is context only, not proof.",
    "no_games": "No games match this team and scope.",
    "low_sample": f"Some figures rest on fewer than {LOW_SAMPLE} observations; treat them as anecdotes.",
    "fearless": "No champion is repeated within a series, so each champion can be picked at most once per series. Series rates are fairer than game rates.",
    "association": "Objective profiles by champion show association, not cause.",
}


def caveats(*codes):
    return [{"code": c, "text": CAVEATS[c]} for c in dict.fromkeys(c for c in codes if c)]


def rate(count, n):
    return {"count": count, "n": n, "pct": round(100 * count / n, 1) if n else None}


def mean(total, n, digits=0):
    return round(total / n, digits) if n else None


def differs(count, n, base, min_points=10):
    """+1 / -1 if a rate sits clearly above / below base (two standard errors and min_points), else 0."""
    if n < LOW_SAMPLE or base is None:
        return 0
    p = count / n
    if abs(p - base) * 100 < min_points or abs(p - base) < 2 * math.sqrt(base * (1 - base) / n):
        return 0
    return 1 if p > base else -1


class Games:
    """Which games count. era is explicit so that eras are never mixed by accident."""

    def __init__(self, era: str, sub_era: str | None = None, format: str | None = None, game_no: int | None = None):
        if sub_era and era != "all" and not sub_era.startswith(era):
            raise HTTPException(422, f"sub_era {sub_era} is not part of era {era}")
        self.era, self.sub_era, self.format, self.game_no = era, sub_era, format, game_no

    def where(self):
        parts, args = ["1"], []
        for sql, value in (("g.era = ?", None if self.era == "all" else int(self.era)), ("g.sub_era = ?", self.sub_era),
                           ("s.format = ?", self.format), ("g.game_no = ?", self.game_no)):
            if value is not None:
                parts.append(sql)
                args.append(value)
        return " AND ".join(parts), args

    def caveat_codes(self):
        spans_both = self.era == "all" and not self.sub_era
        in_2025 = spans_both or (self.sub_era or self.era).startswith("2025")
        return [spans_both and "era_blended", spans_both and "plates_2026", in_2025 and not self.sub_era and "patch_15_9"]


class TakeFilter:
    """Query parameters shared by the summary and the take list."""

    def __init__(
        self,
        era: Era = Query(description="Required. 'all' blends rule sets and says so in the response."),
        sub_era: SubEra | None = None,
        phase: Phase = Query("mid_late", description="mid_late: from 14:00 on. early: before 14:00."),
        family: list[Family] | None = Query(None, description="Repeat to combine families."),
        contest_class: Contest | None = None,
        exclude_forced_gives: bool = Query(False, description=f"Drop gives where {FORCED_GIVE_DEAD}+ of the conceding team were already dead."),
    ):
        self.games = Games(era, sub_era)
        self.phase, self.family, self.contest_class, self.exclude_forced_gives = phase, family, contest_class, exclude_forced_gives

    def where(self):
        """Everything except exclude_forced_gives, whose removals the summary still counts."""
        sql, args = self.games.where()
        if self.phase != "all":
            sql += f" AND o.clock_s {'>=' if self.phase == 'mid_late' else '<'} {MID_LATE_S}"
        if self.family:
            sql += f" AND o.family IN ({','.join('?' * len(self.family))})"
            args += self.family
        if self.contest_class:
            sql += " AND o.contest_class = ?"
            args.append(self.contest_class)
        return sql, args

    def scope(self):
        return {"era": self.games.era, "sub_era": self.games.sub_era, "phase": self.phase, "family": self.family,
                "contest_class": self.contest_class, "exclude_forced_gives": self.exclude_forced_gives}

    def caveat_codes(self):
        hides_grubs = self.phase == "mid_late" and (not self.family or "voidgrubs" in self.family)
        return ["inferred", *self.games.caveat_codes(), hides_grubs and "grubs_phase"]


def team_or_404(db, team_id):
    row = db.execute("SELECT team_id, name FROM teams WHERE team_id = ?", (team_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"Unknown team_id {team_id}")
    return dict(row)


@lru_cache(maxsize=1)
def champion_keys():
    return json.loads((Path(__file__).parent / "champion_keys.json").read_text(encoding="utf-8"))


def icon_key(champion):
    return champion_keys()["keys"].get(champion)


