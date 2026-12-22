CREATE TABLE build_info (key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE teams (team_id TEXT PRIMARY KEY, name TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE series (
  series_id TEXT PRIMARY KEY, event TEXT NOT NULL, stage TEXT, league TEXT NOT NULL,
  format TEXT NOT NULL, start_utc TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE games (
  game_id TEXT PRIMARY KEY, series_id TEXT NOT NULL REFERENCES series, game_no INTEGER NOT NULL,
  patch TEXT NOT NULL, era INTEGER NOT NULL, sub_era TEXT NOT NULL, duration_s INTEGER NOT NULL,
  blue_team_id TEXT NOT NULL REFERENCES teams, red_team_id TEXT NOT NULL REFERENCES teams,
  winner_team_id TEXT NOT NULL REFERENCES teams, first_pick_team_id TEXT NOT NULL REFERENCES teams,
  prev_loser_team_id TEXT REFERENCES teams,  -- heuristic context, not proof of who held First Selection
  draft_complete INTEGER NOT NULL,           -- all 20 actions present
  events_complete INTEGER NOT NULL,          -- 0: the feed starts late, inside or just before this game's draft
  UNIQUE (series_id, game_no)
) WITHOUT ROWID;
CREATE TABLE game_players (
  game_id TEXT NOT NULL REFERENCES games, slot INTEGER NOT NULL,  -- 0-4 blue, 5-9 red; indexes window_positions
  team_id TEXT NOT NULL, player_id TEXT NOT NULL, player_name TEXT NOT NULL,
  champion_id TEXT NOT NULL, champion TEXT NOT NULL,
  kills INTEGER NOT NULL, deaths INTEGER NOT NULL, assists INTEGER NOT NULL,
  PRIMARY KEY (game_id, slot)
) WITHOUT ROWID;
CREATE TABLE draft_actions (
  game_id TEXT NOT NULL REFERENCES games, seq INTEGER NOT NULL, type TEXT NOT NULL,
  team_id TEXT NOT NULL, champion_id TEXT NOT NULL, champion TEXT NOT NULL,
  PRIMARY KEY (game_id, seq)
) WITHOUT ROWID;
CREATE TABLE objective_takes (
  take_id INTEGER PRIMARY KEY, game_id TEXT NOT NULL REFERENCES games,
  clock_s INTEGER NOT NULL, start_clock_s INTEGER NOT NULL,  -- differ only for grouped Voidgrubs
  family TEXT NOT NULL, subtype TEXT NOT NULL, count INTEGER NOT NULL, team_id TEXT NOT NULL,
  x INTEGER NOT NULL, y INTEGER NOT NULL,                    -- pit centre
  allies_near INTEGER NOT NULL, enemies_2000 INTEGER NOT NULL, enemies_3000 INTEGER NOT NULL,
  enemies_dead INTEGER NOT NULL,                             -- enemies dead at the take
  contest_class TEXT NOT NULL, gold_diff INTEGER NOT NULL    -- taking minus conceding, total gold earned
);
CREATE TABLE trade_windows (
  take_id INTEGER PRIMARY KEY REFERENCES objective_takes, other_team_id TEXT NOT NULL,  -- conceding team
  towers INTEGER NOT NULL, plates INTEGER NOT NULL, inhibitors INTEGER NOT NULL, epics INTEGER NOT NULL,
  conceding_kills INTEGER NOT NULL, taking_kills INTEGER NOT NULL,
  gold_diff_delta_60s INTEGER NOT NULL,                      -- same sign convention as gold_diff
  truncated INTEGER NOT NULL, trade_class TEXT NOT NULL
);
CREATE TABLE window_events (
  take_id INTEGER NOT NULL REFERENCES objective_takes, seq INTEGER NOT NULL, offset_s INTEGER NOT NULL,
  kind TEXT NOT NULL, team_id TEXT, target TEXT NOT NULL, x INTEGER, y INTEGER,
  PRIMARY KEY (take_id, seq)
) WITHOUT ROWID;
CREATE TABLE window_positions (
  take_id INTEGER NOT NULL REFERENCES objective_takes, offset_s INTEGER NOT NULL,
  positions BLOB NOT NULL,                                   -- macrodelta.rules.decode_positions
  PRIMARY KEY (take_id, offset_s)
) WITHOUT ROWID;
CREATE TABLE gold_timeline (
  game_id TEXT NOT NULL REFERENCES games, clock_s INTEGER NOT NULL,
  gold_diff INTEGER NOT NULL,                                -- blue minus red, total gold earned
  PRIMARY KEY (game_id, clock_s)
) WITHOUT ROWID;
