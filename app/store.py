"""SQLite storage and the adaptive skill-rating model."""
import json
import math
import os
import sqlite3
import threading
from datetime import datetime, timezone

from .catalog import SKILL_IDS, LEVELS, SUBJECTS

DATA_DIR = os.environ.get("DATA_DIR", os.path.join(os.path.dirname(__file__), "..", "data"))
os.makedirs(DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(DATA_DIR, "trainer.db")

_lock = threading.RLock()
_conn = sqlite3.connect(DB_PATH, check_same_thread=False)
_conn.row_factory = sqlite3.Row
_conn.execute("PRAGMA journal_mode=WAL")
_conn.execute("PRAGMA foreign_keys=ON")

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS problems(
  id INTEGER PRIMARY KEY, created_at TEXT, subject TEXT, level TEXT, focus TEXT,
  difficulty REAL, title TEXT, source TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS attempts(
  id INTEGER PRIMARY KEY, problem_id INTEGER REFERENCES problems(id),
  started_at TEXT, updated_at TEXT, submitted_at TEXT, graded_at TEXT,
  status TEXT, text_answer TEXT DEFAULT '', doc_html TEXT DEFAULT '', sheet TEXT DEFAULT '',
  score REAL, feedback TEXT, error TEXT, rated INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS ratings(skill TEXT PRIMARY KEY, rating REAL, n INTEGER);
CREATE TABLE IF NOT EXISTS rating_history(
  id INTEGER PRIMARY KEY, ts TEXT, attempt_id INTEGER, skill TEXT, before REAL, after REAL, score REAL);
CREATE TABLE IF NOT EXISTS overall_history(
  id INTEGER PRIMARY KEY, ts TEXT, attempt_id INTEGER, overall REAL, ratings TEXT);
CREATE TABLE IF NOT EXISTS gen_jobs(
  id INTEGER PRIMARY KEY, created_at TEXT, status TEXT, params TEXT, attempt_id INTEGER, error TEXT);
CREATE INDEX IF NOT EXISTS ix_att_problem ON attempts(problem_id);
"""

DEFAULT_SETTINGS = {"target_level": "intern", "default_level": "intern", "default_focus": "avionics"}
START_RATING = {"intern": 12, "se1": 32, "se2": 57, "senior": 80}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def q(sql, args=(), one=False):
    with _lock:
        cur = _conn.execute(sql, args)
        rows = cur.fetchall()
    rows = [dict(r) for r in rows]
    return (rows[0] if rows else None) if one else rows


def x(sql, args=()):
    with _lock:
        cur = _conn.execute(sql, args)
        _conn.commit()
        return cur.lastrowid


def init():
    with _lock:
        _conn.executescript(SCHEMA)
        cols = {r[1] for r in _conn.execute("PRAGMA table_info(attempts)")}
        if "dav_token" not in cols:
            _conn.execute("ALTER TABLE attempts ADD COLUMN dav_token TEXT")
        _conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_att_token ON attempts(dav_token)")
        _conn.commit()
    for k, v in DEFAULT_SETTINGS.items():
        x("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))
    for s in SKILL_IDS:
        x("INSERT OR IGNORE INTO ratings(skill,rating,n) VALUES(?,?,0)", (s, START_RATING["intern"]))
    if not q("SELECT 1 FROM overall_history LIMIT 1"):
        snapshot(None)


def get_settings():
    return {r["key"]: r["value"] for r in q("SELECT key,value FROM settings")}


def set_settings(d):
    for k, v in d.items():
        if k in DEFAULT_SETTINGS:
            x("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (k, str(v)))


def get_ratings():
    r = {row["skill"]: row["rating"] for row in q("SELECT skill,rating FROM ratings")}
    return {s: r.get(s, START_RATING["intern"]) for s in SKILL_IDS}


def overall(ratings=None):
    r = ratings or get_ratings()
    return sum(r.values()) / len(r)


def snapshot(attempt_id):
    r = get_ratings()
    x("INSERT INTO overall_history(ts,attempt_id,overall,ratings) VALUES(?,?,?,?)",
      (now(), attempt_id, overall(r), json.dumps(r)))


def recalibrate(level):
    """Reset all skills to the start rating for a level (keeps history)."""
    base = START_RATING.get(level, 12)
    x("UPDATE ratings SET rating=?, n=0", (base,))
    snapshot(None)


# ---- adaptive model ----------------------------------------------------------

def expected(rating, difficulty):
    # A learner whose rating equals the difficulty is expected to score ~70%.
    return 1 / (1 + math.exp((difficulty - rating) / 10 - 0.847))


def target_difficulty(subject, level):
    ratings = get_ratings()
    skills = next((s[2] for s in SUBJECTS if s[0] == subject), SKILL_IDS[:1])
    r = 0.7 * ratings[skills[0]] + 0.3 * (ratings[skills[1]] if len(skills) > 1 else ratings[skills[0]])
    d = r + 4
    lo, hi = LEVELS[level][1], LEVELS[level][2]
    return max(lo, min(hi, d))


def weakest_subject():
    ratings = get_ratings()
    weak = min(ratings, key=ratings.get)
    counts = {r["subject"]: r["c"] for r in q(
        "SELECT p.subject, COUNT(*) c FROM attempts a JOIN problems p ON p.id=a.problem_id GROUP BY p.subject")}
    cands = [s for s in SUBJECTS if s[2][0] == weak] or [s for s in SUBJECTS if weak in s[2]]
    cands.sort(key=lambda s: counts.get(s[0], 0))
    return cands[0][0]


def apply_grade(attempt_id, difficulty, skill_scores):
    """Update skill ratings from one graded attempt. Returns list of changes."""
    changes = []
    for skill, score in skill_scores.items():
        if skill not in SKILL_IDS:
            continue
        try:
            score = max(0.0, min(100.0, float(score)))
        except (TypeError, ValueError):
            continue
        row = q("SELECT rating,n FROM ratings WHERE skill=?", (skill,), one=True)
        before, n = row["rating"], row["n"]
        k = 14 if n < 5 else 9
        after = max(0.0, min(100.0, before + k * (score / 100 - expected(before, difficulty))))
        x("UPDATE ratings SET rating=?, n=n+1 WHERE skill=?", (after, skill))
        x("INSERT INTO rating_history(ts,attempt_id,skill,before,after,score) VALUES(?,?,?,?,?,?)",
          (now(), attempt_id, skill, before, after, score))
        changes.append({"skill": skill, "before": before, "after": after, "score": score})
    x("UPDATE attempts SET rated=1 WHERE id=?", (attempt_id,))
    snapshot(attempt_id)
    return changes
