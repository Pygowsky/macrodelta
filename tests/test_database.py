"""Checks on the built macrodelta.db."""

import json
import sqlite3
import unittest

from macrodelta import rules
from macrodelta.feed import ROOT

DB = ROOT / "macrodelta.db"


@unittest.skipUnless(DB.exists(), "build macrodelta.db first")
class Database(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect(DB.as_uri().replace("file:///", "file:/") + "?mode=ro", uri=True)
        cls.info = dict(cls.db.execute("SELECT key, value FROM build_info"))

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def one(self, sql, *args):
        return self.db.execute(sql, args).fetchone()[0]

    def none(self, sql, *args):
        self.assertEqual(self.db.execute(sql, args).fetchmany(5), [])

    def test_integrity(self):
        self.assertEqual(self.one("PRAGMA integrity_check"), "ok")
        self.none("PRAGMA foreign_key_check")

    def test_only_valid_games(self):
        self.assertEqual(dict(self.db.execute("SELECT era, COUNT(*) FROM games GROUP BY era")), {2025: 1253, 2026: 444})
        self.none("SELECT game_id FROM games WHERE winner_team_id NOT IN (blue_team_id, red_team_id)")

    def test_side_and_pick_records_match_phase_0(self):
        rows = self.db.execute("""SELECT era, first_pick_team_id = blue_team_id, winner_team_id = blue_team_id, COUNT(*)
                                  FROM games GROUP BY 1, 2, 3""").fetchall()
        self.assertEqual({r[:3]: r[3] for r in rows}, {(2025, 1, 1): 651, (2025, 1, 0): 602, (2026, 1, 1): 116,
                                                       (2026, 1, 0): 89, (2026, 0, 0): 112, (2026, 0, 1): 127})

    def test_cloud9_2026_matches_phase_0(self):
        rows = self.db.execute("""SELECT blue_team_id = :t, first_pick_team_id = :t, SUM(winner_team_id = :t), COUNT(*) FROM games
                                  WHERE era = 2026 AND :t IN (blue_team_id, red_team_id) GROUP BY 1, 2""", {"t": "47351"})
        self.assertEqual({r[:2]: r[2:] for r in rows}, {(1, 1): (9, 11), (1, 0): (17, 23), (0, 1): (16, 31), (0, 0): (6, 13)})

    def test_sub_era_and_patch_agree(self):
        for patch, sub, era in self.db.execute("SELECT DISTINCT patch, sub_era, era FROM games"):
            self.assertEqual(sub, rules.sub_era(patch))
            self.assertEqual(sub[:4], str(era))

    def test_no_slay_dragon_and_no_atakhan_in_2026(self):
        self.assertEqual({r[0] for r in self.db.execute("SELECT DISTINCT family FROM objective_takes")},
                         {"drake", "elder", "baron", "herald", "voidgrubs", "atakhan"})
        self.none("SELECT 1 FROM objective_takes JOIN games USING (game_id) WHERE family = 'atakhan' AND era = 2026")

    def test_epic_totals_match_final_box_scores(self):
        rows = self.db.execute("SELECT era, family, SUM(count) FROM objective_takes JOIN games USING (game_id) GROUP BY 1, 2")
        self.assertEqual({(e, f): n for e, f, n in rows}, {
            (2025, "drake"): 5612, (2025, "elder"): 122, (2025, "baron"): 1407, (2025, "herald"): 1253, (2025, "voidgrubs"): 5322,
            (2025, "atakhan"): 1238, (2026, "drake"): 2082, (2026, "elder"): 53, (2026, "baron"): 648, (2026, "herald"): 435, (2026, "voidgrubs"): 1310})
        self.assertEqual(json.loads(self.info["reconciliation_mismatches"]).keys() - {"draft", "team_kills"}, set())

    def test_no_duplicate_takes(self):
        self.none("SELECT game_id, clock_s, family FROM objective_takes WHERE family <> 'voidgrubs' GROUP BY 1, 2, 3 HAVING COUNT(*) > 1")
        self.none("""SELECT a.take_id FROM objective_takes a JOIN objective_takes b ON a.game_id = b.game_id AND a.family = b.family
                     AND a.take_id < b.take_id AND b.clock_s - a.clock_s < 200 WHERE a.family IN ('drake', 'elder', 'baron')""")
        self.none("""SELECT o.game_id FROM objective_takes o JOIN games g USING (game_id) WHERE family = 'voidgrubs'
                     GROUP BY o.game_id HAVING SUM(count) > CASE g.sub_era WHEN '2025_pre_15_9' THEN 6 ELSE 3 END""")

    def test_bogus_clocks_are_gone(self):
        self.assertEqual(sum(json.loads(self.info["bogus_clock_events_dropped"]).values()), 728)
        self.none("SELECT take_id FROM objective_takes JOIN games USING (game_id) WHERE clock_s > duration_s OR clock_s < 300")
        self.none("""SELECT e.take_id FROM window_events e JOIN objective_takes USING (take_id) JOIN games USING (game_id)
                     WHERE clock_s + offset_s > duration_s + 1 OR ABS(offset_s) > 60""")
        self.none("SELECT game_id FROM gold_timeline JOIN games USING (game_id) WHERE clock_s > duration_s")

    def test_contest_class_is_reproducible_from_stored_columns(self):
        column = f"enemies_{rules.CONTEST_RADIUS}"
        for enemies, label in self.db.execute(f"SELECT DISTINCT {column}, contest_class FROM objective_takes"):
            self.assertEqual(label, rules.contest_class(enemies))
        self.none("SELECT take_id FROM objective_takes WHERE enemies_2000 > enemies_3000 OR enemies_3000 > 5 OR allies_near > 5")

    def test_trade_windows_follow_the_rules_and_events(self):
        rows = self.db.execute("SELECT truncated, epics, inhibitors, towers, plates, conceding_kills, taking_kills, trade_class FROM trade_windows")
        keys = ("truncated", "epics", "inhibitors", "towers", "plates", "conceding_kills", "taking_kills")
        for *values, label in rows:
            self.assertEqual(rules.trade_class(**dict(zip(keys, values))), label)
        for column, kind in {"epics": "epic", "inhibitors": "inhibitor", "towers": "tower", "plates": "plate", "conceding_kills": "kill"}.items():
            self.none(f"""SELECT take_id FROM trade_windows w WHERE {column} <>
                          (SELECT COUNT(*) FROM window_events e WHERE e.take_id = w.take_id AND kind = ? AND team_id = w.other_team_id)""", kind)
        self.none("SELECT take_id FROM trade_windows JOIN objective_takes USING (take_id) WHERE team_id = other_team_id")
        self.assertEqual(self.one("SELECT COUNT(*) FROM trade_windows"), self.one("SELECT COUNT(*) FROM objective_takes"))

    def test_prev_loser(self):
        self.none("SELECT game_id FROM games WHERE game_no = 1 AND prev_loser_team_id IS NOT NULL")
        self.none("""SELECT g.game_id FROM games g JOIN games p ON p.series_id = g.series_id AND p.game_no = g.game_no - 1
                     WHERE g.prev_loser_team_id IS NOT CASE WHEN p.winner_team_id = p.blue_team_id THEN p.red_team_id ELSE p.blue_team_id END""")
        self.assertEqual(self.info["draft_undos_replayed"], "461")
        self.assertIn("never records", self.info["prev_loser_note"])

    def test_incomplete_flags(self):
        got = {r[0] for r in self.db.execute("SELECT series_id FROM games WHERE events_complete = 0")}
        self.assertEqual(got, {"2885349", "2901035", "2885357", "2908840", "2911117"})  # the sixth, 2914481, is invalid
        self.assertEqual(self.one("SELECT COUNT(*) FROM games WHERE draft_complete = 0"), 13)

    def test_players(self):
        self.none("SELECT game_id FROM game_players GROUP BY game_id HAVING COUNT(*) <> 10 OR COUNT(DISTINCT champion_id) <> 10")
        self.none("""SELECT game_id FROM game_players JOIN games USING (game_id)
                     WHERE team_id <> CASE WHEN slot < 5 THEN blue_team_id ELSE red_team_id END""")
        self.none("""SELECT p.game_id FROM game_players p LEFT JOIN draft_actions d
                     ON d.game_id = p.game_id AND d.champion_id = p.champion_id AND d.type = 'pick' AND d.team_id = p.team_id
                     JOIN games g ON g.game_id = p.game_id WHERE d.seq IS NULL AND g.draft_complete = 1""")

    def test_first_pick_team_made_the_first_pick(self):
        self.none("""SELECT g.game_id FROM games g WHERE first_pick_team_id <>
                     (SELECT team_id FROM draft_actions d WHERE d.game_id = g.game_id AND type = 'pick' ORDER BY seq LIMIT 1)""")

    def test_position_blobs(self):
        seen = 0
        for (blob,) in self.db.execute("SELECT positions FROM window_positions WHERE take_id % 25 = 0"):
            players = rules.decode_positions(blob)
            seen += 1
            self.assertTrue(all(p["x"] is None or (-500 <= p["x"] <= 16500 and -500 <= p["y"] <= 16500) for p in players))
        self.assertGreater(seen, 1000)


if __name__ == "__main__":
    unittest.main()
