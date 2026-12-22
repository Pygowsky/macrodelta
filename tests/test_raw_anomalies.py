"""Known feed anomalies, checked by re-reading the raw feeds independently of the parser."""

import json
import sqlite3
import unittest
from collections import Counter
from compression import zstd

from macrodelta.feed import DATA_DIR, ROOT, feed_path, parse_series

RESTART, UNDO, TWO_SESSIONS = "2877305", "2759883", "2885343"
DB = ROOT / "macrodelta.db"


def raw_events(series_id):
    with zstd.open(feed_path(series_id), "rt", encoding="utf-8") as f:
        for line in f:
            yield from json.loads(line)["events"]


@unittest.skipUnless(DATA_DIR.exists(), "raw data not available")
class Anomalies(unittest.TestCase):
    def test_restarted_game_leaves_nothing_behind(self):
        starts, undone, takes = [], [], Counter()
        for e in raw_events(RESTART):
            if e["type"] == "series-started-game":
                starts.append(e["target"]["id"])
            elif e["type"] == "series-!started-game":
                undone.append(e["target"]["id"])
            elif e["action"] == "completed" and e["target"]["type"] in ("slayBaron", "slayRiftHerald", "slayElderDragon"):
                takes[e["target"]["type"]] += 1
        self.assertEqual(len(undone), 1)
        games = parse_series(RESTART)["games"]
        # A restart may reuse the id or issue a new one; either way each kept game appears once.
        self.assertEqual(len({g["game_id"] for g in games}), len(games))
        self.assertEqual(sorted(g["game_no"] for g in games), list(range(1, len(games) + 1)))
        self.assertEqual(len(starts) - 1, len(games))
        kept = Counter(t["subtype"] for g in games for t in g["takes"])
        self.assertEqual((kept["baron"], kept["herald"], kept["elder"]), (takes["slayBaron"], takes["slayRiftHerald"], takes["slayElderDragon"]))
        self.assertEqual([g["checks"] for g in games], [[] for _ in games])
        if DB.exists():
            db = sqlite3.connect(DB)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM games WHERE game_id = ? AND ? NOT IN (SELECT value FROM json_each(?))",
                                        (undone[0], undone[0], json.dumps([g["game_id"] for g in games]))).fetchone()[0], 0)
            n = db.execute("SELECT COUNT(*) FROM objective_takes JOIN games USING (game_id) WHERE series_id = ?", (RESTART,)).fetchone()[0]
            db.close()
            self.assertEqual(n, sum(len(g["takes"]) for g in games))

    def test_draft_undos_are_applied_before_first_pick(self):
        undos = sum(e["action"] in ("!picked", "!banned") for e in raw_events(UNDO))
        self.assertGreater(undos, 0)
        parsed = parse_series(UNDO)
        self.assertEqual(parsed["draft_undos_all"], undos)
        self.assertTrue(all("draft" not in g["checks"] for g in parsed["games"]))

    @unittest.skipUnless(DB.exists(), "build macrodelta.db first")
    def test_windows_match_an_independent_recount(self):
        """Recompute gold swings and structure counts for one Cloud9 series straight from raw states."""
        gold, towers = {}, []
        for e in raw_events("2893371"):
            games = (e.get("seriesState") or {}).get("games") or []
            delta = (e.get("seriesStateDelta") or {}).get("games") or []
            if len(games) != 1 or not delta or e["type"] == "player-lost-statusEffect":
                continue
            clock = (games[0].get("clock") or {}).get("currentSeconds")
            teams = {t["id"]: t.get("totalMoneyEarned") for t in games[0].get("teams") or []}
            if clock is not None and len(teams) == 2 and None not in teams.values():
                gold.setdefault(games[0]["id"], {})[clock] = teams
            if e["type"].endswith("-destroyed-tower"):
                towers.append((games[0]["id"], clock, e["target"]["id"]))
        db = sqlite3.connect(DB)
        rows = db.execute("""SELECT game_id, clock_s, team_id, other_team_id, gold_diff, gold_diff_delta_60s, towers, blue_team_id
                             FROM objective_takes JOIN trade_windows USING (take_id) JOIN games USING (game_id) WHERE series_id = '2893371'""").fetchall()
        db.close()
        self.assertGreater(len(rows), 10)
        for gid, clock, team, other, diff, delta, count, blue in rows:
            at = lambda t: (lambda g: g[team] - g[other])(gold[gid][max(c for c in gold[gid] if c <= t)])
            self.assertEqual(diff, at(clock))
            self.assertEqual(delta, at(clock + 60) - at(clock - 60))
            lost_by = "blue" if team == blue else "red"  # towers the conceding team destroyed belong to the taking team
            self.assertEqual(count, sum(g == gid and abs(c - clock) <= 60 and t.startswith(lost_by) for g, c, t in towers))

    def test_second_session_is_not_loaded(self):
        parsed = parse_series(TWO_SESSIONS)
        self.assertEqual([g["game_no"] for g in parsed["games"]], [1, 2])


if __name__ == "__main__":
    unittest.main()
