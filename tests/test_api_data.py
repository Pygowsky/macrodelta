"""Data endpoints, checked against direct SQL on the same database."""

import pytest

from backend.common import champion_keys
from macrodelta.rules import decode_positions

C9, T1 = "47351", "47494"
JOINED = "objective_takes o JOIN trade_windows w USING (take_id) JOIN games g USING (game_id)"
ENDPOINTS = [("/api/meta", {}), ("/api/macro/summary", {"team_id": C9, "era": "2026"}), ("/api/macro/takes", {"team_id": C9, "era": "2026"}),
             ("/api/macro/takes/15617", {}), ("/api/series/matrix", {"team_id": C9}), ("/api/series/watchlist", {"team_id": C9, "era": "2026"})]


@pytest.mark.parametrize("path, params", ENDPOINTS)
def test_every_response_has_n_and_caveats(data, path, params):
    body = data(path, **params)
    assert body["n"] and all(c["code"] and c["text"] for c in body["caveats"])
    assert "scope" in body or "eras" in body


def test_meta(data, db):
    body = data("/api/meta")
    teams = {t["team_id"]: t for t in body["teams"]}
    lck = [t for t in teams.values() if "LCK" in t["leagues"]]
    assert len(lck) == 10 and all(t["availability"] == "2025_only" and t["games"]["2026"] == 0 for t in lck)
    assert teams[C9]["availability"] == "both" and teams[C9]["games"] == {"2025": 64, "2026": 78}
    assert {s["sub_era"]: s["n"] for s in body["sub_eras"]} == {"2025_pre_15_9": 525, "2025_post_15_9": 728, "2026": 444}
    assert body["build_info"]["contest_radius"] == 2000 and "first match wins" in body["build_info"]["trade_rule"]
    assert body["field_notes"]["allies_near"].startswith("Excludes dead allies")
    keys = body["champions"]["keys"]
    assert (body["champions"]["version"], keys["Wukong"], keys["Renata Glasc"], keys["LeBlanc"], keys["Kai'Sa"]) == ("16.24.1", "MonkeyKing", "Renata", "Leblanc", "Kaisa")
    used = {r[0] for r in db.execute("SELECT champion FROM game_players UNION SELECT champion FROM draft_actions")}
    assert used <= champion_keys()["keys"].keys()


def test_era_is_required_and_isolated(client, data):
    for path in ("/api/macro/summary", "/api/macro/takes", "/api/series/watchlist"):
        assert client.get(path, params={"team_id": C9}).status_code == 422
    total = lambda era: data("/api/macro/summary", team_id=C9, era=era, phase="all")
    y25, y26, both = total("2025"), total("2026"), total("all")
    assert "atakhan" in y25["scout"]["conceding"]["by_family"] and "atakhan" not in y26["scout"]["conceding"]["by_family"]
    assert list(y25["baseline"]["n_total_by_era"]) == ["2025"] and list(y26["baseline"]["n_total_by_era"]) == ["2026"]
    for role in ("conceding", "taking"):
        assert y25["scout"][role]["n_total"] + y26["scout"][role]["n_total"] == both["scout"][role]["n_total"]
    codes = lambda body: {c["code"] for c in body["caveats"]}
    assert "era_blended" in codes(both) and "era_blended" not in codes(y25) | codes(y26)
    assert {t["era"] for t in data("/api/macro/takes", team_id=C9, era="2025", limit=100)["takes"]} == {2025}


def test_sub_era(client, data):
    parts = [data("/api/macro/summary", team_id=T1, era="2025", sub_era=s)["scout"]["conceding"]["n_total"] for s in ("2025_pre_15_9", "2025_post_15_9")]
    assert sum(parts) == data("/api/macro/summary", team_id=T1, era="2025")["scout"]["conceding"]["n_total"] and all(parts)
    assert client.get("/api/macro/summary", params={"team_id": C9, "era": "2026", "sub_era": "2025_pre_15_9"}).status_code == 422


def test_mid_late_is_the_default_phase(data, db):
    get = lambda **p: data("/api/macro/summary", team_id=C9, era="2026", **p)
    default, early, everything = get(), get(phase="early"), get(phase="all")
    assert default["scope"]["phase"] == "mid_late" and default == get(phase="mid_late")
    for role, column in (("conceding", "w.other_team_id"), ("taking", "o.team_id")):
        want = db.execute(f"SELECT COUNT(*) FROM {JOINED} WHERE era = 2026 AND {column} = ? AND clock_s >= 840", (C9,)).fetchone()[0]
        assert default["scout"][role]["n_total"] == want
        assert want + early["scout"][role]["n_total"] == everything["scout"][role]["n_total"]
    assert min(t["clock_s"] for t in data("/api/macro/takes", team_id=C9, era="2026", limit=100)["takes"]) >= 840


def test_exclude_forced_gives(data, db):
    get = lambda **p: data("/api/macro/summary", team_id=C9, era="2026", exclude_truncated=False, **p)["scout"]["conceding"]
    kept, dropped = get(), get(exclude_forced_gives=True)
    forced = db.execute(f"""SELECT COUNT(*) FROM {JOINED} WHERE era = 2026 AND w.other_team_id = ? AND clock_s >= 840
                            AND contest_class = 'give' AND enemies_dead >= 3""", (C9,)).fetchone()[0]
    assert forced > 0 and kept["n_forced_gives"] == dropped["n_forced_gives"] == forced
    assert kept["n"] - dropped["n"] == forced and kept["n_total"] == dropped["n_total"]
    assert kept["contest_class"]["contest"]["count"] == dropped["contest_class"]["contest"]["count"]
    listed = data("/api/macro/takes", team_id=C9, era="2026", exclude_forced_gives=True, limit=100)["takes"]
    assert not any(t["contest_class"] == "give" and t["enemies_dead"] >= 3 for t in listed)


def test_truncated_windows_leave_rates_but_not_totals(data):
    default = data("/api/macro/summary", team_id=C9, era="2026")["scout"]["conceding"]
    everything = data("/api/macro/summary", team_id=C9, era="2026", exclude_truncated=False)["scout"]["conceding"]
    assert default["n_truncated"] > 0 and default["n"] + default["n_truncated"] == default["n_total"] == everything["n"]
    assert "game_end" not in default["trade_class"] and everything["trade_class"]["game_end"]["count"] == default["n_truncated"]
    for card in (default, everything):
        assert sum(c["count"] for c in card["trade_class"].values()) == card["n"] == sum(c["count"] for c in card["contest_class"].values())


def test_summary_numbers_match_sql(data, db):
    body = data("/api/macro/summary", team_id=T1, era="2025", family="baron", contest_class="give", self_team_id=C9)
    card = body["scout"]["conceding"]
    n, delta, major = db.execute(f"""SELECT COUNT(*), AVG(gold_diff_delta_60s), SUM(epics + inhibitors + towers > 0) FROM {JOINED} WHERE era = 2025
        AND w.other_team_id = ? AND clock_s >= 840 AND family = 'baron' AND contest_class = 'give' AND NOT truncated""", (T1,)).fetchone()
    assert (card["n"], card["avg_gold_diff_delta_60s"], card["major_return"]["count"]) == (n, round(delta), major)
    assert card["avg_gold_swing_for_team"] == -card["avg_gold_diff_delta_60s"]
    assert list(card["by_family"]) == ["baron"] and body["self_scout"]["team"]["team_id"] == C9


def test_team_without_games_in_scope(data):
    body = data("/api/macro/summary", team_id=T1, era="2026")
    assert body["scout"]["conceding"]["n"] == 0 and body["scout"]["conceding"]["major_return"]["pct"] is None
    assert "no_games" in {c["code"] for c in body["caveats"]}
    assert data("/api/series/watchlist", team_id=T1, era="2026")["champions"] == []
    assert data("/api/series/matrix", team_id=T1, era="2026")["n"] == {"2026": 0}


def test_unknown_ids_and_page_limits(client, data):
    assert client.get("/api/macro/summary", params={"team_id": "nope", "era": "2026"}).status_code == 404
    for take_id in ("0", "999999", "9" * 30):
        assert client.get(f"/api/macro/takes/{take_id}").status_code == 404
    assert client.get("/api/macro/takes", params={"team_id": C9, "era": "2026", "limit": 101}).status_code == 422
    assert client.get("/api/macro/takes", params={"era": "2026"}).status_code == 422  # no team, no dump


def test_take_pages_do_not_overlap(data):
    pages = [data("/api/macro/takes", team_id=C9, era="2026", limit=40, offset=o) for o in range(0, 480, 40)]
    ids = [t["take_id"] for p in pages for t in p["takes"]]
    assert len(ids) == len(set(ids)) == pages[0]["n"]


def test_replay_payload_matches_the_database(data, db):
    """Use a take that has both a dead player and a jump, so the flags are really exercised."""
    take_id = next(t for t, blob in db.execute("SELECT take_id, positions FROM window_positions WHERE take_id > 14000 ORDER BY take_id, offset_s")
                   if {(False, False), (True, True)} <= {(p["alive"], p["jump"]) for p in decode_positions(blob)})
    body = data(f"/api/macro/takes/{take_id}")
    stored = db.execute("SELECT offset_s, positions FROM window_positions WHERE take_id = ? ORDER BY offset_s", (take_id,)).fetchall()
    assert [f["offset_s"] for f in body["window_positions"]] == [r[0] for r in stored]
    for frame, (_, blob) in zip(body["window_positions"], stored):
        assert [{k: p[k] for k in ("x", "y", "alive", "jump")} for p in frame["players"]] == decode_positions(blob)
        assert [p["slot"] for p in frame["players"]] == list(range(10))
    flat = [p for f in body["window_positions"] for p in f["players"]]
    assert {p["alive"] for p in flat} == {p["jump"] for p in flat} == {True, False}
    assert body["objective_take"]["take_id"] == body["trade_window"]["take_id"] == take_id
    assert len(body["players"]) == 10 and all(p["icon_key"] for p in body["players"])
    assert len(body["window_events"]) == db.execute("SELECT COUNT(*) FROM window_events WHERE take_id = ?", (take_id,)).fetchone()[0]
    assert all(e["target_slot"] is not None for e in body["window_events"] if e["kind"] == "kill")
    assert body["gold_timeline"] and all(abs(g["offset_s"]) <= 120 for g in body["gold_timeline"])
    assert any("jump" in rule for rule in body["trail_rules"]["break_when"])


def test_cloud9_matrix_matches_phase_1(data):
    body = data("/api/series/matrix", team_id=C9)
    record = lambda era: {(c["side"], c["pick"]): (c["wins"], c["n"]) for c in body["eras"][era]["matrix"]}
    assert record("2026") == {("blue", "first"): (9, 11), ("blue", "second"): (17, 23), ("red", "first"): (16, 31), ("red", "second"): (6, 13)}
    old = body["eras"]["2025"]
    assert old["confounded"] and old["by_pick"] is None and body["n"] == {"2026": 78, "2025": 64}
    assert {(c["side"], c["pick"]) for c in old["matrix"] if c["possible"]} == {("blue", "first"), ("red", "second")}
    assert all(c["n"] == 0 for c in old["matrix"] if not c["possible"])
    assert {"first_selection", "confounded_2025"} <= {c["code"] for c in body["caveats"]}


def test_matrix_baseline_and_filters(client, data):
    block = data("/api/series/matrix", team_id=C9, era="2026", game_1_vs_later=True)["eras"]["2026"]
    assert {(c["side"], c["pick"]): (c["all_teams_win_rate"]["count"], c["all_teams_win_rate"]["n"]) for c in block["matrix"]} == {
        ("blue", "first"): (116, 205), ("blue", "second"): (127, 239), ("red", "first"): (112, 239), ("red", "second"): (89, 205)}
    assert block["game_1"]["n"] + block["later_games"]["n"] == 78 and block["game_1"]["n"] == 27
    previous = block["previous_game"]
    assert previous["heuristic"] and previous["after_loss"]["n"] + previous["after_win"]["n"] == block["later_games"]["n"]
    assert data("/api/series/matrix", team_id=C9, era="2026", game_no=1)["n"]["2026"] == 27
    by_format = [data("/api/series/matrix", team_id=C9, era="2026", format=f)["n"]["2026"] for f in ("best-of-1", "best-of-3", "best-of-5")]
    assert sum(by_format) == 78
    assert client.get("/api/series/matrix", params={"team_id": C9, "game_no": 1, "game_1_vs_later": True}).status_code == 422


def test_watchlist(data, db):
    body = data("/api/series/watchlist", team_id=C9, era="2026", limit=50)
    champions = {c["champion"]: c for c in body["champions"]}
    assert body["n"] == {"games": 78, "series": 27}
    for name in ("Ziggs", "Jarvan IV"):
        picks, wins = db.execute("""SELECT COUNT(*), SUM(winner_team_id = team_id) FROM game_players JOIN games USING (game_id)
                                    WHERE team_id = ? AND era = 2026 AND champion = ?""", (C9, name)).fetchone()
        bans = db.execute("""SELECT COUNT(*) FROM draft_actions JOIN games USING (game_id) WHERE type = 'ban' AND team_id <> ? AND era = 2026
                             AND ? IN (blue_team_id, red_team_id) AND champion = ?""", (C9, C9, name)).fetchone()[0]
        c = champions[name]
        assert (c["picks"]["n"], c["picks"]["wins"], c["bans_against"]["n"]) == (picks, wins, bans)
    assert sum(p["n"] for p in body["players"]) == 78 * 5
    assert all(c["bans_against"]["series_rate"]["count"] <= 27 for c in body["champions"])
    summary = data("/api/macro/summary", team_id=C9, era="2026")["scout"]["conceding"]
    assert (body["team_profile"]["n"], body["team_profile"]["major_return"]) == (summary["n"], summary["major_return"])


def test_roster_replacements_are_not_flex_picks(data):
    """Zven and Tactical both played Ezreal for Cloud9 in 2026, but never in the same line-up."""
    champions = {c["champion"]: c for c in data("/api/series/watchlist", team_id=C9, era="2026", limit=50)["champions"]}
    assert "signature" in champions["Ezreal"]["tags"] and "flex" not in champions["Ezreal"]["tags"]


def test_split_stints_are_marked(data):
    """APA and Loki both played Orianna mid for Cloud9 in 2026, never in the same line-up."""
    champions = {c["champion"]: c for c in data("/api/series/watchlist", team_id=C9, era="2026", limit=50)["champions"]}
    orianna = champions["Orianna"]
    assert orianna["split_stint"] and {p["player_name"] for p in orianna["picked_by"]} == {"APA", "Loki"}
    for c in champions.values():
        assert sum(p["n"] for p in c["picked_by"]) == c["picks"]["n"]
        assert len(c["picked_by"]) > 1 or not c["split_stint"]


@pytest.mark.parametrize("order", ["asc", "desc"])
def test_takes_sort_across_all_pages(data, order):
    def every(sort):
        pages = [data("/api/macro/takes", team_id=C9, era="2026", sort=sort, order=order, limit=100, offset=o) for o in range(0, 500, 100)]
        rows = [t for p in pages for t in p["takes"]]
        assert len(rows) == len({t["take_id"] for t in rows}) == pages[0]["n"]
        return rows

    gold = [t["gold_diff_delta_60s"] * (1 if t["role"] == "taking" else -1) for t in every("gold")]
    assert gold == sorted(gold, reverse=order == "desc")
    clock = [t["clock_s"] for t in every("clock")]
    assert clock == sorted(clock, reverse=order == "desc")
    major = [t["epics"] + t["inhibitors"] + t["towers"] > 0 for t in every("return")]
    assert major == sorted(major, reverse=order == "desc")
