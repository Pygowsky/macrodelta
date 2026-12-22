"""Read-only access to macrodelta.db. The file may be missing or half-uploaded at any time."""

import json
import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUIRED = {"build_info", "teams", "series", "games", "game_players", "draft_actions", "objective_takes",
            "trade_windows", "window_events", "window_positions", "gold_timeline"}


class DatabaseUnavailable(Exception):
    pass


def db_path():
    return Path(os.environ.get("DB_PATH") or ROOT / "macrodelta.db")


def connect():
    path = db_path()
    if not path.is_file():
        raise DatabaseUnavailable("database file not found")
    try:
        # mode=ro never creates or modifies the file.
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, check_same_thread=False)
    except sqlite3.Error as error:
        raise DatabaseUnavailable("database file cannot be opened") from error
    db.row_factory = sqlite3.Row
    return db


def status():
    """-> (ready, row_counts or None, reason or None). Never raises."""
    try:
        db = connect()
    except DatabaseUnavailable as error:
        return False, None, str(error)
    try:
        pages, size = (db.execute(f"PRAGMA {p}").fetchone()[0] for p in ("page_count", "page_size"))
        if db_path().stat().st_size < pages * size:
            return False, None, "database file is incomplete"
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if not REQUIRED <= tables:
            return False, None, "database is missing tables"
        row = db.execute("SELECT value FROM build_info WHERE key = 'row_counts'").fetchone()
        return (True, json.loads(row[0]), None) if row else (False, None, "database has no build info")
    except (sqlite3.Error, OSError, ValueError):
        return False, None, "database file is not readable"
    finally:
        db.close()


def get_db():
    """FastAPI dependency: one short-lived connection per request."""
    db = connect()
    try:
        yield db
    finally:
        db.close()
