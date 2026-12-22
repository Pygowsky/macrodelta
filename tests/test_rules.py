"""Pure rule tests: no database or raw data needed."""

import unittest

from macrodelta import rules
from macrodelta.feed import group_takes, is_jump, near_players

NOTHING = dict(truncated=False, epics=0, inhibitors=0, towers=0, plates=0, conceding_kills=0, taking_kills=0)


class Rules(unittest.TestCase):
    def test_sub_era(self):
        for patch, want in {"15.1": "2025_pre_15_9", "15.8": "2025_pre_15_9", "15.9": "2025_post_15_9",
                            "15.10": "2025_post_15_9", "16.1": "2026", "16.17": "2026"}.items():
            self.assertEqual(rules.sub_era(patch), want)

    def test_contest_thresholds(self):
        self.assertEqual([rules.contest_class(n) for n in range(6)], ["give", "give", "unclear", "contest", "contest", "contest"])

    def test_trade_precedence(self):
        everything = dict(epics=1, inhibitors=1, towers=1, plates=1, conceding_kills=3, taking_kills=0)
        steps = [("game_end", dict(everything, truncated=True)), ("objective_trade", everything),
                 ("objective_trade", dict(inhibitors=1)), ("tower_trade", dict(towers=1, plates=2, conceding_kills=2)),
                 ("kill_trade", dict(plates=1, conceding_kills=1)), ("plate_trade", dict(plates=1, conceding_kills=1, taking_kills=1)),
                 ("no_return", dict(conceding_kills=1, taking_kills=2)), ("no_return", {})]
        for want, args in steps:
            self.assertEqual(rules.trade_class(**{**NOTHING, **args}), want)

    def test_positions_round_trip(self):
        points = [(i * 1500, -300 + i) for i in range(9)] + [None]
        out = rules.decode_positions(rules.encode_positions(points, [i != 2 for i in range(10)], [i == 5 for i in range(10)]))
        self.assertEqual([(p["x"], p["y"]) for p in out], points[:9] + [(None, None)])
        self.assertEqual([p["alive"] for p in out], [i != 2 for i in range(10)])
        self.assertEqual([p["jump"] for p in out], [i == 5 for i in range(10)])

    def test_dead_players_never_count_as_near(self):
        snaps = [(100, {"a": (0, 0), "b": (0, 0), "c": (9000, 0)}, {}, frozenset({"b"}))]
        self.assertEqual(near_players(snaps, [100], ["a", "b", "c"], (0, 0), 105, 2000, 15), {"a"})
        self.assertEqual(near_players(snaps, [100], ["a"], (0, 0), 116, 2000, 15), set())  # before the lookback

    def test_grub_grouping(self):
        grub = lambda clock, team: (clock, team, "slayVoidGrub", 0, 0)
        takes = group_takes([grub(480, "A"), grub(490, "B"), grub(500, "A"), grub(800, "A")])
        self.assertEqual([(t["team"], t["start"], t["clock"], t["count"]) for t in takes],
                         [("B", 490, 490, 1), ("A", 480, 500, 2), ("A", 800, 800, 1)])

    def test_slay_dragon_is_not_an_epic(self):
        self.assertNotIn("slayDragon", rules.EPICS)

    def test_recall_is_a_jump_and_walking_is_not(self):
        self.assertTrue(is_jump((7000, 7000), (400, 400), 2))
        self.assertFalse(is_jump((7000, 7000), (8500, 7000), 2))


if __name__ == "__main__":
    unittest.main()
